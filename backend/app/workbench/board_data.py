"""Small per-board observation index. Job content remains in the R3 repository."""

from copy import deepcopy
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import select, tuple_

from app.applications.domain import digest
from app.campaigns.prospects import normalized_company
from app.models import Job
from app.opportunities.identity import identify
from app.opportunities.projections import relevant
from app.repositories.planning import PlanningState


def scope(source):
    return (
        source.adapter,
        ("eu:" if source.region == "eu" else "") + source.board,
        source.mode == "fixture",
    )


def public_link(job):
    # A reference never grants fetch or application authority.
    if job.source == "freehire":
        return job.source_metadata["provenance"]
    link = str(job.application_url)
    if job.source == "greenhouse":
        url = urlsplit(link)
        if (
            url.netloc not in {"boards.greenhouse.io", "job-boards.greenhouse.io"}
            or url.path.strip("/") != f"{job.board}/jobs/{job.external_id}"
        ):
            return None
        return f"https://{url.netloc}{url.path}"
    return job.source_metadata.get("hosted_url", link)


def observe(s, plan, data, source, batch, counts, now):
    at = datetime.fromtimestamp(now, UTC).isoformat()
    items = data.setdefault("items", {})
    changes = dict(
        changed=0,
        unchanged=0,
        closed=0,
        reopened=0,
        newAlerts=0,
        filtered=0,
        manualReviews=0,
        incompleteReviews=0,
        events=[],
    )
    for review in counts.get("duplicate_reviews", []):
        changes[
            "manualReviews" if review["status"] == "manual_review" else "incompleteReviews"
        ] += 1
    local = deepcopy(plan.data.get("workbench", {}))
    alerts = local.setdefault("boardAlerts", [])
    seen = set(local.get("boardNotified", []))
    for key, job in {j.external_id: j for j in batch.jobs}.items():
        raw = job.model_dump(mode="json", exclude={"discovered_at", "source_metadata"})
        meta = {
            k: v
            for k, v in job.source_metadata.items()
            if k not in {"observed_at", "last_seen_at", "updated_at", "closed_at"}
        }
        material = digest([raw, meta])
        identity = identify(raw)
        alias = digest(
            [
                job.is_fixture,
                normalized_company(job.company),
                identity.canonical_url or raw["application_url"],
            ]
        )
        previous = items.get(key)
        kind = "new"
        if previous:
            if previous["closed"]:
                kind = "reopened"
            else:
                kind = "changed" if previous["material"] != material else "unchanged"
            changes[kind] += 1
        if kind != "unchanged":
            changes["events"].append([key, kind, material])
        items[key] = dict(
            material=material,
            alias=alias,
            closed=False,
            link=public_link(job),
            url=previous["url"] if previous else raw["application_url"],
            pay=meta.get("compensation"),
            upstream=meta.get("original_source") if job.source == "freehire" else None,
            original=bool(meta.get("original_application_url")),
            company=job.company,
        )
        if not relevant(raw) or (
            job.application_deadline and job.application_deadline <= job.discovered_at
        ):
            changes["filtered"] += 1
            continue
        watched = (
            local.get("companies", {}).get(normalized_company(job.company), {}).get("watching")
        )
        if (
            kind == "new"
            and watched
            and alias not in seen
            and key not in batch.evidence.get("unlisted_ids", [])
        ):
            seen.add(alias)
            alerts.append(
                dict(
                    id=alias,
                    title=job.title,
                    company=job.company,
                    at=at,
                    source=source.id,
                    recorded=job.is_fixture,
                )
            )
            changes["newAlerts"] += 1
    active = {j.external_id for j in batch.jobs}
    for key in set(batch.evidence.get("unlisted_ids", [])):
        if key in items:
            items[key]["unlisted"] = True
    for key in set(batch.evidence.get("closed_ids", [])) - active:
        previous = items.get(key)
        if previous and not previous["closed"]:
            previous["closed"] = True
            changes["closed"] += 1
            changes["events"].append([key, "closed", previous["material"]])
    if changes["newAlerts"]:
        local["boardAlerts"] = alerts[-200:]
        local["boardNotified"] = sorted(seen)
        plan.data = {**plan.data, "workbench": local}
    return changes


def project(s, access, base):
    from app.workbench.boards import slot

    configured = {
        slot(v): v
        for v in access.sources.values()
        if (v.mode == "fixture") == bool(access.transport)
    }
    registry = {}
    for row in s.scalars(select(PlanningState).where(PlanningState.id.in_(configured))):
        if row.data.get("items"):
            registry[scope(configured[row.id])] = (row.data, configured[row.id])
    if not registry:
        return base
    entries = {}
    aliases = set()
    statement = (
        select(Job)
        .where(tuple_(Job.source, Job.board, Job.is_fixture).in_(list(registry)))
        .order_by(Job.id)
    )
    for job in s.scalars(statement.execution_options(yield_per=256)):
        data, source = registry[job.source, job.board, job.is_fixture]
        record = data["items"].get(job.external_id)
        if not record:
            continue
        aliases.update([job.application_url, record["url"]])
        if record.get("unlisted"):
            continue
        last = data["last"]
        stale = last["status"] in {"failed", "partial", "cancelled"}
        pay = record["pay"]
        if isinstance(pay, dict):
            parts = pay.get("components") or []
            ranges = [
                " ".join(
                    str(x)
                    for x in (
                        part.get("currency"),
                        part.get("min"),
                        "to",
                        part.get("max"),
                        part.get("interval"),
                    )
                    if x is not None
                )
                for part in parts
                if part.get("min") is not None and part.get("max") is not None
            ]
            pay = pay.get("summary") or " / ".join(ranges)
        item = dict(
            source=job.source,
            board=job.board,
            external_id=job.external_id,
            is_fixture=job.is_fixture,
            title=job.title,
            company=job.company,
            location=job.location or "",
            description=job.description or "",
            work_mode=job.work_mode or "unknown",
            application_url=record["url"],
            matching=[],
            closed=record["closed"],
            stale=stale,
            observed_at=job.last_seen_at.isoformat(),
            posted_at=job.published_at.isoformat() if job.published_at else None,
            deadline=job.application_deadline.isoformat() if job.application_deadline else None,
            source_link=record["link"],
            source_label=source.id,
            stipend=pay if isinstance(pay, str) else None,
        )
        if job.source == "freehire":
            if not relevant(item):
                continue
            origin = record.get("upstream")
            item.update(
                route="unverified",
                aggregator=True,
                original_available=record.get("original", False),
                upstream=origin[:100] if isinstance(origin, str) else None,
            )
        group = entries.setdefault(record["alias"], [])
        group.append(item)
    result = []
    for group in entries.values():
        current = max(group, key=lambda j: (not j["closed"], not j["stale"], j["observed_at"]))
        # Keep the first canonical URL for earlier bookmarks across confirmed aliases.
        result.append(
            {
                **current,
                "company": group[0]["company"],
                "application_url": group[0]["application_url"],
                "origins": group,
            }
        )
    return result + [j for j in base if j.get("application_url") not in aliases]
