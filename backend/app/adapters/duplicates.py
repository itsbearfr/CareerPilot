"""Review candidates, never automatic cross-provider merges or application clearance."""

import re
from collections import defaultdict
from itertools import islice

from sqlalchemy import func, select

from app.models import Job

COMPANY_BATCH = 256
REVIEW_LIMIT = 200


def key(value):
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def candidates(session, source, fixture, companies):
    company = func.lower(Job.company)
    # Apply both exclusions before numbering. Each company gets its own
    # overflow sentinel regardless of how many other companies are requested.
    ranked = (
        select(
            company.label("company"),
            Job.id,
            Job.title,
            func.row_number().over(partition_by=company, order_by=Job.id).label("position"),
        )
        .where(Job.is_fixture == fixture, Job.source != source, company.in_(companies))
        .subquery()
    )
    query = (
        select(ranked.c.company, ranked.c.id, ranked.c.title)
        .where(ranked.c.position <= REVIEW_LIMIT + 1)
        .order_by(ranked.c.id)
        .execution_options(ingestion_path="review", ingestion_rows=len(companies))
    )
    grouped = defaultdict(list)
    for name, job_id, title in session.execute(query):
        grouped[name].append((job_id, key(title)))
    return grouped


def duplicate_reviews(session, jobs):
    # Look up each scope and company once. Evidence still belongs to every
    # original observation, including repeated identities and earlier titles.
    scopes = defaultdict(lambda: defaultdict(list))
    reviews = []
    for job in jobs:
        result = []
        reviews.append(result)
        scopes[job.source, job.is_fixture][job.company.lower()].append((job, result))
    for (source, fixture), groups in scopes.items():
        pending = iter(groups)
        while companies := list(islice(pending, COMPANY_BATCH)):
            matches = candidates(session, source, fixture, companies)
            for company in companies:
                existing = matches.get(company, ())
                if not existing:
                    continue
                titles = defaultdict(list)
                for other_id, title in existing[:REVIEW_LIMIT]:
                    titles[title].append(other_id)
                for job, result in groups[company]:
                    if len(existing) > REVIEW_LIMIT:
                        result.append(
                            {"external_id": job.external_id, "status": "coverage_incomplete"}
                        )
                    for other_id in titles.get(key(job.title), ()):
                        result.append(
                            {
                                "external_id": job.external_id,
                                "other_job_id": other_id,
                                "status": "manual_review",
                                "reason": "same_company_title",
                                "merge_authorized": False,
                            }
                        )
    return [entry for result in reviews for entry in result]
