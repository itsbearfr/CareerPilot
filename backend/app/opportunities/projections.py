"""Pure legacy opportunity projection; read decisions never grant action authority."""

import re

from app.matching.application_policy import catalog_policy
from app.opportunities.identity import legacy_key


def relevant(job):
    return bool(
        re.search(r"\bintern(?:ship)?\b", job.get("title", ""), re.I)
        and re.search(
            r"software|\bsde\b|\bai\b|\bml\b|machine|deep learning|data scien|python|"
            r"backend|full.?stack|engineer|developer",
            job.get("title", ""),
            re.I,
        )
    )


def project_catalog(catalog, *, read_only=False):
    from app.browser.routing import for_job, route_snapshot

    rows = catalog_policy(catalog, read_only=read_only)
    if not rows:
        return []
    with route_snapshot():
        return _project(rows, for_job)


def _project(rows, for_job):
    result = []
    for j in rows:
        routing = for_job(j)
        # New observed hard requirements supersede metadata-only catalog triage.
        # The immutable catalog and historical packages are not rewritten.
        conflicts = routing.get("eligibility_conflicts", [])
        if conflicts:
            j["eligibility"] = "ineligible"
            for evaluation in j.get("matching", []):
                policy = evaluation["application_policy"]
                policy.update(
                    eligibility="ineligible",
                    preparation_permitted=False,
                    eligibility_allows_authorized_submission=False,
                    hard_conflicts=sorted(set(policy["hard_conflicts"] + conflicts)),
                    explanation="Fresh employer requirements conflict with approved profile facts",
                )
        result.append({**j, "key": legacy_key(j), "relevant": relevant(j), "portal_route": routing})
    return result
