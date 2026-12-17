"""Fixed loopback bridge to the canonical executor. No direct Gmail/DB writes."""

import hashlib
import hmac
import json
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8015"
SCOPE = b"careerpilot-workspace-outreach-v1"


def scoped_key(key):
    return hmac.new(key.encode(), SCOPE, hashlib.sha256).hexdigest()


class OutreachBridge:
    def __init__(self, credential_path, client_factory=httpx.Client):
        self.path, self.client_factory = Path(credential_path), client_factory

    def __call__(self, *, count, target, operation_id, execute=False):
        dispatch_started = False
        try:
            key = json.loads(self.path.read_text("utf-8"))["key"]
            if len(key) < 32:
                raise ValueError("credential_invalid")
            with self.client_factory(
                trust_env=False, follow_redirects=False, timeout=120
            ) as client:
                headers = {"Origin": BASE, "x-workspace-key": scoped_key(key)}
                preview = client.post(
                    BASE + "/api/workflows/outreach-preview",
                    json={"count": count, "target": target},
                    headers=headers,
                )
                if preview.status_code != 200:
                    return {
                        "status": "unavailable",
                        "sent": 0,
                        "reason": "campaign_chat_bridge_not_active",
                    }
                plan = preview.json()
                if (
                    execute
                    and not plan.get("candidates")
                    and plan.get("reason") == "no_fresh_verified_contact"
                ):
                    prepared = client.post(
                        BASE + "/api/workflows/outreach-prepare",
                        json={"count": count, "target": target, "operation_id": operation_id},
                        headers=headers,
                    )
                    if prepared.status_code != 200:
                        return {
                            "status": "held",
                            "sent": 0,
                            "reason": "verification_unavailable_no_send",
                        }
                    plan = prepared.json()
                if not execute or not plan.get("candidates"):
                    return plan
                dispatch_started = True
                response = client.post(
                    BASE + "/api/workflows/outreach-request",
                    json={
                        "operation_id": operation_id,
                        "count": count,
                        "target": target,
                        "selection_hash": plan["selection_hash"],
                    },
                    headers=headers,
                )
                if response.status_code != 200:
                    return {
                        "status": "reconciliation_required",
                        "sent": None,
                        "reason": "dispatch_response_not_confirmed",
                        "operation_id": operation_id,
                    }
                return response.json()
        except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError):
            # A lost response may hide an accepted send. No retry or success inference.
            return {
                "status": "reconciliation_required" if dispatch_started else "unavailable",
                "sent": None if dispatch_started else 0,
                "reason": "executor_response_uncertain"
                if dispatch_started
                else "campaign_preview_unavailable_no_send_attempted",
                "operation_id": operation_id,
            }
