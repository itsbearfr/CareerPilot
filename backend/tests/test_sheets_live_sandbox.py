import json
from types import SimpleNamespace

import httpx
import pytest
from app.applications.domain import ApplicationError
from app.integrations.google_readonly import GoogleReadError
from app.integrations.sheets_live_sandbox import TABS, TITLE, LiveSandboxSheets, creation_body
from app.integrations.sheets_oauth import SCOPES, validate


class Server:
    def __init__(self):
        self.rows = {name: [headers.copy()] for name, headers in TABS.items()}
        self.requests = []
        self.bad_identity = False
        self.lose_ack = False
        self.sid = "synthetic-created-sheet"

    def handle(self, r):
        self.requests.append(r)
        assert r.url.host == "sheets.googleapis.com"
        assert r.url.path.startswith("/v4/spreadsheets/" + self.sid)
        if "/values/" not in r.url.path:
            return httpx.Response(
                200,
                json={
                    "spreadsheetId": self.sid,
                    "properties": {"title": "Wrong" if self.bad_identity else TITLE},
                    "sheets": [{"properties": {"title": k}} for k in TABS],
                    "developerMetadata": [
                        {
                            "metadataKey": "careerpilot_integration_sandbox",
                            "metadataValue": "synthetic-marker",
                        }
                    ],
                },
            )
        tab = r.url.path.split("/values/")[1].split("!")[0]
        if r.method == "GET":
            return httpx.Response(200, json={"values": self.rows[tab]})
        body = json.loads(r.content)
        assert r.url.params["valueInputOption"] == "RAW"
        if r.method == "POST":
            self.rows[tab].extend(body["values"])
        else:
            number = int(r.url.path.split("!A")[1].split(":")[0])
            while len(self.rows[tab]) < number:
                self.rows[tab].append([])
            self.rows[tab][number - 1] = body["values"][0]
        if self.lose_ack:
            self.lose_ack = False
            raise httpx.ReadTimeout("synthetic")
        return httpx.Response(200, json={"spreadsheetId": self.sid})

    def adapter(self, ids=("synthetic-app",)):
        client = httpx.Client(transport=httpx.MockTransport(self.handle))
        return LiveSandboxSheets(
            client,
            SimpleNamespace(token="synthetic"),
            {
                "created_by_careerpilot": True,
                "title": TITLE,
                "spreadsheet_id": self.sid,
                "marker": "synthetic-marker",
            },
            ids,
        )


def payload():
    return {
        "application_id": "synthetic-app",
        "version": 1,
        "candidate_ref": "sandbox-test",
        "campaign_ref": "sandbox-test",
        "job_key": "sandbox:test",
        "company": "Synthetic Co",
        "title": "Synthetic internship",
        "application_url": "https://company.invalid/job",
        "owner": "bear",
        "mode": "sandbox",
        "status": "approved",
    }


def test_scope_and_creation_do_not_require_account_wide_permissions():
    assert SCOPES == ("https://www.googleapis.com/auth/drive.file",)
    body = creation_body("synthetic-marker")
    assert body["properties"]["title"] == TITLE
    assert {s["properties"]["title"] for s in body["sheets"]} == set(TABS)
    with pytest.raises(GoogleReadError):
        validate(
            SimpleNamespace(
                client_id="client",
                token_uri="https://oauth2.googleapis.com/token",
                granted_scopes=["https://www.googleapis.com/auth/drive"],
                scopes=None,
            ),
            "client",
        )


def test_adapter_rejects_non_app_file_and_changed_marker():
    with pytest.raises(ApplicationError):
        LiveSandboxSheets(None, None, {"spreadsheet_id": "live-tracker"}, [])
    server = Server()
    server.bad_identity = True
    with pytest.raises(ApplicationError, match="identity"):
        server.adapter()


def test_publish_is_raw_idempotent_and_reconciles_lost_ack():
    server = Server()
    adapter = server.adapter()
    p = payload()
    server.lose_ack = True
    with pytest.raises(ApplicationError, match="unconfirmed"):
        adapter.publish(p, {1: p})
    adapter.publish(p, {1: p})
    assert len(server.rows["Queue"]) == 2
    assert len([r for r in server.requests if r.method == "PUT"]) == 1
    assert not any(
        "gmail" in str(r.url) or "drive.googleapis" in str(r.url) for r in server.requests
    )


@pytest.mark.parametrize("fault", ["tamper", "duplicate", "outside_run", "real_url"])
def test_conflicts_and_sandbox_payload_isolation(fault):
    server = Server()
    adapter = server.adapter()
    p = payload()
    adapter.publish(p, {1: p})
    if fault == "tamper":
        server.rows["Queue"][1][2] = "careerpilot"
    if fault == "duplicate":
        server.rows["Queue"].append(server.rows["Queue"][1].copy())
    if fault == "outside_run":
        p["application_id"] = "not-selected"
    if fault == "real_url":
        p["application_url"] = "https://example.com/apply"
    with pytest.raises((ApplicationError, ValueError)):
        adapter.publish(p, {1: p})


def test_event_replay_and_changed_command_detection():
    server = Server()
    adapter = server.adapter()
    c = {"event_id": "synthetic-event", "action": "claim"}
    server.lose_ack = True
    with pytest.raises(ApplicationError):
        adapter.simulate_event("synthetic-app", c)
    adapter.simulate_event("synthetic-app", c)
    assert len(adapter.events()) == 1
    with pytest.raises(ApplicationError, match="payload_changed"):
        adapter.simulate_event("synthetic-app", {**c, "action": "result"})
