"""Offline policy re-evaluation and bounded tracker projection. No external requests."""

import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.matching.application_policy import catalog_policy  # noqa: E402
from verify_recovery_offline import profile_bundles  # noqa: E402

FOLDER = ROOT / "private/milestone2_readiness"


def project_history(snapshot):
    applications, outreach = [], []
    master = snapshot["master"]["value"]["structuredContent"]["values"]
    for number, values in enumerate(master[1:], 6):
        r = [*values, *[""] * (22 - len(values))]
        if not r[0] or r[0] == "Company Name":
            continue
        simulated = bool(
            re.search(r"synthetic|sandbox|trial|dry.run|mock", " ".join(map(str, r)), re.I)
        )
        status = str(r[14]).strip().lower()
        submitted = status in {
            "applied",
            "submitted",
            "assessment",
            "interview",
            "rejected",
            "offer",
        }
        applications.append(
            {
                "company": r[0],
                "title": r[2],
                "url": r[10],
                "status": status,
                "resume": r[16],
                "evidence": r[17],
                "next_action": r[20],
                "applied_at": r[15] or None,
                "assessment_date": r[18] or None,
                "interview_date": r[19] or None,
                "deadline": r[9] or None,
                "row": number,
                "simulated": simulated,
                "verified_submission": bool(submitted and r[17] and not simulated),
                "attribution": "bounded_tracker_record_not_provider_reverification",
            }
        )
    for number, values in enumerate(
        snapshot["outreach"]["value"]["structuredContent"]["values"][1:], 2
    ):
        r = [*values, *[""] * (13 - len(values))]
        if not r[0]:
            continue
        simulated = bool(
            re.search(r"synthetic|sandbox|trial|dry.run|mock", " ".join(map(str, r)), re.I)
        )
        outreach.append(
            {
                "company": r[0],
                "recipient": r[3],
                "role": r[5],
                "sent_at": r[7],
                "subject": r[8],
                "evidence": r[10],
                "reply": r[11],
                "next_action": r[12],
                "simulated": simulated,
                "accepted_record": bool(r[7] and r[10] and not simulated),
                "row": number,
            }
        )
    return {
        "read_at": snapshot["read_at"],
        "applications": applications,
        "outreach": outreach,
        "coverage": "Master A5:V1000; HR Outreach A1:M250; no Gmail read",
        "outstanding_reservations": None,
        "exclusive_application_window": False,
        "bear_report": {
            "at": "2026-12-06T08:53:00+00:00",
            "confirmed_today": 0,
            "target_attempts_found": 0,
            "unknown_reservations": True,
            "live_execution_state": "unknown",
            "attribution": "user_relay_not_direct_api",
        },
    }


def main():
    catalog = catalog_policy(
        json.loads((ROOT / "private/discovery_pilot_v1/catalog.json").read_text())
    )
    (FOLDER / "catalog_v2.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    evaluations = [m["application_policy"] for j in catalog for m in j.get("matching", [])]
    report = {
        "policy": "application_policy_v2",
        "catalog_records": len(catalog),
        "leads": sum(bool(j.get("matching")) for j in catalog),
        "evaluations": len(evaluations),
        "eligibility": dict(Counter(r["eligibility"] for r in evaluations)),
        "preparation_permitted": sum(r["preparation_permitted"] for r in evaluations),
        "submission_authorized": 0,
        "new_external_requests": 0,
    }
    bundles, _, _ = profile_bundles(datetime.now(UTC))
    candidate = bundles[0].candidate.model_dump(mode="json")

    def compact(value):
        if isinstance(value, dict):
            return {k: compact(v) for k, v in value.items() if k != "evidence"}
        if isinstance(value, list):
            return [compact(v) for v in value]
        return value

    profile = {
        "candidate": compact(candidate),
        "availability": {
            b.campaign.track: compact(
                b.candidate.availability[b.campaign.track].model_dump(mode="json")
            )
            for b in bundles
        },
        "answers": compact([a.model_dump(mode="json") for a in bundles[0].answers]),
        "resumes": {
            "ai": "Verified exact local asset; not uploaded",
            "sde": "Awaiting authorized local PDF",
        },
    }
    history = project_history(
        json.loads((FOLDER / "tracker_snapshot.json").read_text(encoding="utf-8"))
    )
    (FOLDER / "product_inputs.json").write_text(
        json.dumps({"profile": profile, "history": history}, indent=2), encoding="utf-8"
    )
    (ROOT / "docs/milestone2_policy_results.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
