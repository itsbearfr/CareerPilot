"""Conservative employer-owned listing contacts; no guessed addresses or aggregator contacts."""

import re
from datetime import UTC, datetime, timedelta

from app.applications.domain import digest


def candidates(catalog, config, *, now=None):
    now = now or datetime.now(UTC)
    facts = config["approved_facts"]
    skills = config["profile"].get("candidate", {}).get("skills", {})
    if skills.get("status") != "verified" or not skills.get("value"):
        return []
    result, companies = [], set()
    for job in catalog:
        if job.get("source") not in {"greenhouse", "lever", "ashby"}:
            continue
        if (
            job.get("resume_family") != "ai"
            or "india" not in (job.get("location") or "").casefold()
        ):
            continue
        observed = datetime.fromisoformat(job.get("observed_at", "1970-01-01T00:00:00+00:00"))
        if observed.tzinfo is None or not timedelta(0) <= now - observed < timedelta(hours=24):
            continue
        company = job["company"]
        brand = re.sub(r"[^a-z0-9]", "", company.casefold())
        if len(brand) < 4 or any(ord(c) < 32 for c in company + job["title"]):
            continue
        description = job.get("description") or ""
        # Only explicit employer invitation close to a public recruitment mailbox.
        matches = re.finditer(
            r"\b(?:apply|applications?|careers|hiring)[^\n]{0,100}?\b((?:careers|jobs|hiring|talent|recruitment|hr)@[a-z0-9.-]+\.[a-z]{2,})\b",
            description,
            re.I,
        )
        for match in matches:
            address = match[1].lower()
            domain = address.split("@")[1]
            if brand not in domain.split(".")[0] or domain in companies:
                continue
            if not any(
                not m.get("categories", {}).get("explicit_hard_failures")
                and not m.get("categories", {}).get("temporary_availability_mismatches")
                for m in job.get("matching", [])
            ):
                continue
            relevant_skills = [
                s
                for s in skills["value"]
                if isinstance(s, str)
                and re.search(r"(?<!\w)" + re.escape(s) + r"(?!\w)", description, re.I)
            ]
            if not relevant_skills:
                continue
            subject = f"AI internship inquiry — {company}"
            body = (
                f"Hello {company} hiring team,\n\n"
                f"I’m interested in your {job['title']} opportunity. "
                f"My verified technical skills include {', '.join(relevant_skills[:5])}. "
                "I would welcome the opportunity to contribute these skills to your team.\n\n"
                f"{facts['degree']}\n"
                f"Summer availability: {facts['availability_summer']}\n"
                f"Remote internship availability: {facts['availability_remote']}\n\n"
                "Would either availability window fit a paid internship with your team? "
                "I am seeking an internship that pays the intern, with no candidate fees. "
                "I can share my verified AI Engineering résumé through your preferred "
                "application route.\n\n"
                f"Thank you,\n{facts['name']}"
            )
            evidence = digest(
                {
                    "url": job["application_url"],
                    "observed_at": job["observed_at"],
                    "invitation": match[0],
                    "description_sha256": digest(description),
                }
            )
            contact = {
                "recipient": address,
                "company_domain": domain,
                "professional": True,
                "source_evidence_sha256": evidence,
            }
            package = {
                "account": config["outreach_package"]["account"],
                "recipient": address,
                "company_domain": domain,
                "subject": subject,
                "body": body,
                "source_review_hash": evidence,
            }
            result.append(
                {
                    "package": package,
                    "contact": contact,
                    "source_url": job["application_url"],
                    "source_sha256": evidence,
                    "source_observed_at": job["observed_at"],
                    "operation_id": "campaign-contact-"
                    + digest([config["campaign_id"], domain])[:36],
                }
            )
            companies.add(domain)
            if len(result) >= 10:
                return result
    return result
