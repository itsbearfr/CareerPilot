"""Private, idempotent contact imports. An import never grants permission to email."""

import csv
import io
import re
import unicodedata
from collections import Counter
from datetime import date
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy import select, text

from app.applications.domain import digest
from app.campaigns.authorization import require
from app.models import RecruiterContact
from app.outreach.execution_domain import MessagePackage, sha

HEADERS = ("company", "email", "type", "sector", "website", "where we found it", "open jobs")
SERVICE = re.compile(
    r"support|ticket|security|privacy|billing|abuse|legal|accommodation|helpdesk|customerservice",
    re.I,
)


def normalized_company(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def public_url(value):
    if not value:
        return None
    p = urlsplit(value)
    return value if p.scheme in {"http", "https"} and p.hostname and not p.username else None


def parse_contacts(raw, snapshot_date):
    require(len(raw) <= 5_000_000, "contact_export_too_large")
    date.fromisoformat(snapshot_date)
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    require(tuple(reader.fieldnames or ()) == HEADERS, "contact_csv_schema_mismatch")
    rows, invalid = [], []
    for number, original in enumerate(reader, 2):
        if number > 10002:
            raise ValueError("contact_row_limit")
        email = (original.get("email") or "").strip().casefold()
        company = normalized_company(original.get("company") or "")
        try:
            MessagePackage.address(email)
            require(
                company
                and len(email) <= 320
                and all(isinstance(v, str) for v in original.values()),
                "invalid_row",
            )
        except ValueError:
            invalid.append(number)
            continue
        local, domain = email.rsplit("@", 1)
        rows.append(
            {
                "email": email,
                "company": company,
                "domain": domain,
                "original": original,
                "row_number": number,
                "website": public_url(original["website"]),
                "source_url": public_url(original["where we found it"]),
                "job_url": public_url(original["open jobs"]),
                "sector": original["sector"].strip() or None,
                "contact_type": original["type"].strip(),
                "source_sha256": sha(raw),
                "snapshot_date": snapshot_date,
                "suppression_reason": "unrelated_service_inbox"
                if SERVICE.search(local)
                else "general_inbox_default_hold"
                if local in {"info", "support"}
                else None,
                "verification": "unverified",
                "funding_stage": None,
                "startup": None,
            }
        )
    return rows, {
        "source_sha256": sha(raw),
        "rows": len(rows) + len(invalid),
        "valid_rows": len(rows),
        "invalid_row_numbers": invalid,
        "unique_emails": len({r["email"] for r in rows}),
        "unique_company_names": len({r["company"] for r in rows}),
        "types": dict(Counter(r["contact_type"] for r in rows)),
        "default_held_rows": sum(bool(r["suppression_reason"]) for r in rows),
    }


def import_contacts(session, rows, *, permission, now):
    require(
        permission.get("personal_job_search") is True and permission.get("evidence_sha256"),
        "dataset_reuse_permission_required",
    )
    require(
        session.get_bind().url.database in {"careerpilot_test", "careerpilot_applications"},
        "contact_import_database_rejected",
    )
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('contact-import',0))"))
    inserted = added = replayed = 0
    for row in rows:
        contact = session.scalar(
            select(RecruiterContact).where(RecruiterContact.email == row["email"])
        )
        provenance = {**row, "reuse_permission": permission}
        key = digest([row["source_sha256"], row["row_number"]])
        if contact is None:
            contact = RecruiterContact(
                id=str(uuid4()),
                email=row["email"],
                company_key=digest(row["company"]),
                details={},
                verified=False,
                opted_out=False,
                discovered_at=now,
            )
            session.add(contact)
            inserted += 1
        sources = contact.details.get("source_imports", {})
        if key in sources:
            require(sources[key]["row"] == provenance, "contact_source_conflict")
            replayed += 1
            continue
        # Never overwrite existing verification, company binding, opt-out or outreach history.
        contact.details = {
            **contact.details,
            "source_imports": {**sources, key: {"row": provenance, "imported_at": now.isoformat()}},
        }
        session.flush()
        added += 1
    return {"inserted_contacts": inserted, "added_source_rows": added, "replayed_rows": replayed}


def select_contact(contacts, *, suppressed_companies=()):
    """One evidence-verified candidate per company; CSV labels alone never qualify."""
    selected = {}
    for c in contacts:
        e = c.details.get("professional_verification", {})
        if not c.verified or c.opted_out or c.company_key in suppressed_companies:
            continue
        if not e.get("current") or not e.get("source_url") or not e.get("evidence_sha256"):
            continue
        local = c.email.split("@", 1)[0]
        if SERVICE.search(local) or local == "info":
            continue
        purpose = e.get("purpose")
        rank = {
            "current_job_invitation": 1,
            "named_recruiter": 2,
            "hiring_inbox": 3,
            "welcomed_professional_enquiry": 4,
            "employment_enquiry": 5,
        }.get(purpose)
        if rank is None:
            continue
        candidate = (rank, c.email, c.id)
        if c.company_key not in selected or candidate < selected[c.company_key]:
            selected[c.company_key] = candidate
    return [value[2] for _, value in sorted(selected.items())]


def enquiries(contacts, config, now):
    """Speculative inquiries require separate company relevance evidence, not a CSV label."""
    selected = set(select_contact(contacts))
    facts = config["approved_facts"]
    skills = config["profile"].get("candidate", {}).get("skills", {})
    if skills.get("status") != "verified":
        return []
    results = []
    for contact in contacts:
        if contact.id not in selected:
            continue
        verified = contact.details["professional_verification"]
        prospect = contact.details.get("prospect", {})
        if not prospect.get("relevance_evidence_sha256") or not prospect.get("relevance_sentence"):
            continue
        from datetime import datetime, timedelta

        checked = datetime.fromisoformat(verified.get("observed_at", "1970-01-01T00:00:00+00:00"))
        if checked.tzinfo is None or not timedelta(0) <= now - checked < timedelta(days=1):
            continue
        matched = [
            skill
            for skill in skills.get("value", [])
            if skill in prospect.get("relevant_candidate_skills", [])
        ]
        if not matched or prospect.get("eligibility_conflict") or prospect.get("candidate_fee"):
            continue
        company, domain = prospect["company"], contact.email.rsplit("@", 1)[1]
        body = (
            f"Hello {company} hiring team,\n\n{prospect['relevance_sentence']} "
            f"My technical experience includes {', '.join(matched[:3])}. "
            "I would welcome a chance to contribute these skills while learning from your team.\n\n"
            f"{facts['degree']}\nSummer availability: {facts['availability_summer']}\n"
            f"Remote availability: {facts['availability_remote']}\n\n"
            "Would you consider a paid AI engineering internship within either window? "
            "This is an exploratory enquiry, not a response to an advertised internship. "
            "I am seeking an internship with no candidate fees.\n\n"
            f"Thank you,\n{facts['name']}"
        )
        evidence = digest([verified, prospect])
        results.append(
            {
                "package": {
                    "account": config["outreach_package"]["account"],
                    "recipient": contact.email,
                    "company_domain": domain,
                    "subject": f"Paid AI internship enquiry — {company}",
                    "body": body,
                    "source_review_hash": evidence,
                },
                "contact": {
                    "recipient": contact.email,
                    "company_domain": domain,
                    "professional": True,
                    "source_evidence_sha256": evidence,
                },
                "source_url": verified["source_url"],
                "source_sha256": evidence,
                "source_observed_at": verified["observed_at"],
                "operation_id": "campaign-prospect-" + digest([config["campaign_id"], domain])[:36],
                "speculative": True,
            }
        )
    return results
