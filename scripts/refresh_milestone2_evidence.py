"""Bind captured static form evidence to private planning inputs, without browser actions."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "private/milestone2_readiness"


def main():
    journal = json.loads((P / "public_verification/journal.json").read_text(encoding="utf-8"))
    catalog = json.loads((P / "catalog_v2.json").read_text(encoding="utf-8"))
    inputs = json.loads((P / "product_inputs.json").read_text(encoding="utf-8"))
    results = {r["id"]: r for r in journal["results"]}
    requests = {r["id"]: r for r in journal["requests"]}
    sources = {"Ethereal Softech": "E1", "Vestval": "V1", "insiderOne AI": "I1", "Hevo Data": "L1"}
    fields = {
        "Ethereal Softech": (
            "E2",
            [
                ("name", "Full name", True, "full_name"),
                ("email", "Email", True, "contact_email"),
                ("phone", "WhatsApp / Phone", True, None),
                ("role", "Applying for", False, "role"),
                ("cv", "CV: PDF/DOC/DOCX, up to 2 MB", False, "resume"),
                ("portfolio", "Portfolio / LinkedIn / GitHub", False, None),
                ("message", "Tell us about yourself", True, "introduction"),
                ("consent", "Privacy policy and storage consent", True, "personal_confirmation"),
            ],
        ),
        "Vestval": (
            "V2",
            [
                ("full_name", "Full name", True, "full_name"),
                ("email", "Email", True, "contact_email"),
                ("phone", "Phone", False, None),
                ("linkedin_url", "LinkedIn", False, None),
                ("portfolio_url", "Portfolio", False, None),
                ("availability", "Availability", False, "availability"),
                ("role_type", "Role type", True, "role_type"),
                ("area_of_interest", "Area of interest", True, "area"),
                ("experience_level", "Experience level", True, "experience"),
                ("resume", "Résumé PDF, max 8 MB", False, "resume"),
                ("motivation", "Why Vestval? AI Intern", False, "introduction"),
                (
                    "consent",
                    "Application processing and contact consent",
                    True,
                    "personal_confirmation",
                ),
            ],
        ),
    }
    profile = inputs["profile"]
    profile["forms"] = {}
    observed = []
    for job in catalog:
        source = results.get(sources.get(job["company"]))
        if not source or source.get("status") != 200:
            continue
        text = source["text"]
        job["verification"] = {
            "at": journal["started_at"],
            "source_url": source["url"],
            "source_sha256": requests[source["id"]]["sha256"],
            "scope": "static_public_only",
        }
        job["stipend"] = (
            "paid"
            if any(
                q in text
                for q in [
                    "monthly stipend",
                    "monthly stipend benchmarked",
                    "paid, full-time, 6-month internship",
                ]
            )
            else "unknown"
        )
        job["work_mode"] = {
            "Ethereal Softech": "onsite",
            "insiderOne AI": "remote",
            "Hevo Data": "onsite",
        }.get(job["company"], "unknown")
        if job["company"] == "Vestval":
            job["work_mode"] = "remote" if "Remote (India)" in text else "unknown"
        job["duration_months"] = 6 if "6-month internship" in text else None
        if job["company"] in fields:
            ident, questions = fields[job["company"]]
            form = results[ident]
            if form.get("status") != 200:
                continue
            names = {f.get("name") for f in form["fields"]}
            if any(q[0] not in names for q in questions):
                raise ValueError("captured_form_mapping_changed")
            profile["forms"][job["application_url"]] = {
                "url": form["url"],
                "sha256": requests[ident]["sha256"],
                "captured_at": journal["started_at"],
                "dynamic_verified": False,
                "questions": [
                    {"key": k, "label": label, "required": required, "mapping": mapping}
                    for k, label, required, mapping in questions
                ],
                "required_basis": "native_and_visible_labels_conservatively_reviewed",
                "file_max_bytes": 2 * 1024 * 1024 if ident == "E2" else 8 * 1024 * 1024,
                "honeypot": "website" if ident == "E2" else "company_url_extra",
                "manual_gates": ["personal_consent", "human_preview", "runtime_access_checks"],
            }
        observed.append(
            {
                "company": job["company"],
                "url": job["application_url"],
                "stipend": job["stipend"],
                "static_verified": True,
            }
        )
    (P / "catalog_v2.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    (P / "product_inputs.json").write_text(json.dumps(inputs, indent=2), encoding="utf-8")
    report = {
        "manifest_sha256": journal["manifest_sha256"],
        "get_requests": len(journal["requests"]),
        "elapsed_seconds": journal["elapsed_seconds"],
        "bytes": sum(r["bytes"] for r in journal["requests"]),
        "public_requests_only": True,
        "browser_sessions": 0,
        "writes": 0,
        "results": [
            {k: r[k] for k in ("id", "status", "reason") if k in r} for r in journal["results"]
        ],
        "observations": observed,
        "form_mappings": len(profile["forms"]),
        "tracker_snapshot_sha256": hashlib.sha256(
            (P / "tracker_snapshot.json").read_bytes()
        ).hexdigest(),
        "history_clearance": "no_target_attempt_recorded_capacity_and_concurrency_unknown",
    }
    (ROOT / "docs/milestone2_public_results.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"form_mappings": len(profile["forms"]), "external_requests": 0}))


if __name__ == "__main__":
    main()
