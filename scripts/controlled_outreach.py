"""Attended outreach CLI. Default dry-run: no DB/vault/network. No automatic migrations."""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.integrations.gmail_controlled_send import (  # noqa: E402
    ControlledGmail,
    ReadAcceptanceApproval,
    load_capability,
)
from app.outreach import execution_ledger as ledger  # noqa: E402
from app.outreach.execution_domain import (  # noqa: E402
    Baseline,
    LegacyAttempt,
    MessagePackage,
    SendApproval,
    mime,
    require,
    sha,
)


def private_path(value):
    path = Path(value).resolve()
    require(path.is_relative_to((ROOT / "private").resolve()), "private_path_required")
    return path


def read(value):
    path = private_path(value)
    require(path.stat().st_size <= 1_000_000, "input_too_large")
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="plan",
        choices=[
            "plan",
            "baseline",
            "arm",
            "stop",
            "optout",
            "hold",
            "import",
            "reserve",
            "execute",
            "status",
            "recover",
            "reconcile",
            "delivery",
        ],
    )
    parser.add_argument(
        "--request", required=True, help="Private JSON; see verification documentation"
    )
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--commit", action="store_true", help="Explicitly mutate the provisioned journal"
    )
    parser.add_argument(
        "--live", action="store_true", help="Explicit provider access; never default"
    )
    parser.add_argument("--client-json", help="Existing authorized Desktop client file")
    args = parser.parse_args()
    output = private_path(args.output)
    request = read(args.request)
    require(output != private_path(args.request), "input_output_must_differ")
    p = MessagePackage.model_validate(request["package"]) if "package" in request else None
    if not args.commit or args.action == "plan":
        require(not args.live, "dry_run_cannot_access_provider")
        result = {
            "mode": "dry_run",
            "action": args.action,
            "provider_access": False,
            "journal_changed": False,
            "sending_authorized": False,
        }
        if p:
            assets = {
                k: private_path(v).read_bytes() for k, v in request.get("asset_paths", {}).items()
            }
            raw = mime(p, request["operation_id"], assets)
            result.update(
                package_sha256=p.fingerprint(),
                content_sha256=p.content_hash(),
                raw_sha256=sha(raw),
                execution_supported=p.mode == "message" and not p.attachments,
            )
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print("Private dry-run report saved. No DB, OAuth or provider access.")
        return
    require(args.action != "plan", "plan_only")
    require(
        args.live == (args.action in {"execute", "reconcile"}), "explicit_provider_mode_required"
    )
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(
        os.environ["OUTREACH_DATABASE_URL"],
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    sessions = sessionmaker(engine)
    try:
        with sessions() as s:
            ledger.isolated(s)  # Validate URL before establishing connection.
        if args.live:
            require(
                engine.url.database == "careerpilot_outreach_pilot", "live_requires_dedicated_pilot"
            )
            require(bool(args.client_json), "existing_client_path_required")
            if args.action == "execute":
                require(sys.stdin.isatty(), "human_attendance_required")
                require(
                    input("Type SEND " + request["operation_id"] + " to confirm: ")
                    == "SEND " + request["operation_id"],
                    "human_confirmation_mismatch",
                )
            import httpx

            with httpx.Client(trust_env=False) as client:
                adapter = ControlledGmail(
                    client,
                    lambda approval, capability: load_capability(
                        args.client_json, approval, client, capability
                    ),
                )
                if args.action == "execute":
                    result = ledger.dispatch(sessions, request["operation_id"], adapter)
                else:
                    result = ledger.reconcile(
                        sessions,
                        request["operation_id"],
                        adapter,
                        ReadAcceptanceApproval.model_validate(request["approval"]),
                    )
        else:
            with sessions.begin() as s:
                result = {"action": args.action, "provider_access": False}
                if args.action == "baseline":
                    ledger.baseline(s, Baseline.model_validate(request["baseline"]))
                elif args.action in {"arm", "stop"}:
                    result["epoch"] = ledger.set_stop(
                        s,
                        request["account"],
                        args.action == "stop",
                        expected_epoch=request.get("expected_epoch"),
                        approval_hash=request.get("approval_hash"),
                    )
                elif args.action == "optout":
                    ledger.opt_out(s, request["account"], request["recipient"])
                elif args.action == "hold":
                    ledger.contact_hold(
                        s,
                        request["account"],
                        request["company_domain"],
                        request["recipient"],
                        request["reason"],
                        request["evidence_hash"],
                    )
                elif args.action == "import":
                    result["legacy_key"] = ledger.import_legacy(
                        s,
                        LegacyAttempt.model_validate(request["attempt"]),
                        manual_resolution=request.get("manual_resolution", False),
                    )
                elif args.action == "reserve":
                    require(p is not None, "package_required")
                    result = ledger.reserve(s, p, SendApproval.model_validate(request["approval"]))
                elif args.action == "status":
                    result = ledger.status(s, request["operation_id"])
                elif args.action == "recover":
                    ledger.recover(s, request["account"])
                elif args.action == "delivery":
                    result = ledger.delivery(
                        s, request["operation_id"], request["state"], request["evidence_hash"]
                    )
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print("Private operation receipt saved. Review its actual status.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print(
            "Controlled outreach stopped. Inspect private journal; never retry an uncertain send."
        )
        raise SystemExit(1) from None
