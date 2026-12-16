"""Review candidates, never automatic cross-provider merges or application clearance."""

import re

from sqlalchemy import func, select

from app.models import Job


def key(value):
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def duplicate_reviews(session, jobs):
    reviews = []
    for job in jobs:
        # Bounded review search. Incomplete review is explicit; no silent 'duplicate-free'.
        existing = list(
            session.scalars(
                select(Job)
                .where(
                    Job.is_fixture == job.is_fixture,
                    Job.source != job.source,
                    func.lower(Job.company) == job.company.lower(),
                )
                .order_by(Job.id)
                .limit(201)
            )
        )
        if len(existing) > 200:
            reviews.append({"external_id": job.external_id, "status": "coverage_incomplete"})
        for other in existing[:200]:
            if key(other.title) == key(job.title):
                reviews.append(
                    {
                        "external_id": job.external_id,
                        "other_job_id": other.id,
                        "status": "manual_review",
                        "reason": "same_company_title",
                        "merge_authorized": False,
                    }
                )
    return reviews
