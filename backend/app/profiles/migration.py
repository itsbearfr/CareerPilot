"""Import reviewed projection data only. The legacy document and planning writers stay put."""

import re
from copy import deepcopy

from sqlalchemy import insert, text, update

from app.applications.domain import digest
from app.profiles import schema_v1 as db
from app.profiles import schemas as m
from app.profiles.store import Conflict, associations, fact, normalized, preference
from app.repositories.planning import PlanningState


def names(value):
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    if not isinstance(value, list):
        raise ValueError
    return value


def prefs(values):
    if not isinstance(values, dict):
        raise ValueError
    return m.Preferences(
        target_roles=names(values.get("target_roles", [])),
        cities=names(values.get("locations", [])),
        track=values.get("track"),
    )


def candidate_facts(candidate, source):
    rows = []
    seen = set()

    def add(kind, item):
        if not isinstance(item, dict):
            raise ValueError
        state = item.get("status")
        if state == "conflicted":
            raise Conflict("legacy_fact_conflict")
        if state not in {None, "unknown", "verified", "proposed", "unverified"}:
            raise ValueError
        value = item.get("value")
        if value is None:
            if state == "verified":
                raise ValueError
            return
        if kind in {"skill", "work_permission"}:
            if not isinstance(value, list):
                raise ValueError
            values = value
        else:
            values = [value]
        for v in values:
            if kind == "graduation_year" and type(v) is int:
                v = str(v)
            if kind == "project" and isinstance(v, dict):
                title = v["title"]
                claim = m.Claim(
                    kind=kind,
                    value=title,
                    project=m.Project.model_validate(
                        {k: x for k, x in v.items() if k in m.Project.model_fields}
                    ),
                )
            else:
                claim = m.Claim(kind=kind, value=v)
            key = (kind, normalized(claim.value))
            if key in seen:
                raise Conflict("duplicate_legacy_fact")
            seen.add(key)
            verified = state == "verified"
            rows.append(
                fact(
                    claim,
                    "legacy_verified" if verified else "legacy",
                    reference=source,
                    quote=claim.value,
                    verified=verified,
                )
            )

    for field, kind in [
        ("full_name", "full_name"),
        ("contact_email", "contact_email"),
        ("degree", "education"),
        ("graduation_year", "graduation_year"),
        ("residence_country", "residence_country"),
        ("authorized_countries", "work_permission"),
        ("skills", "skill"),
    ]:
        if field in candidate:
            add(kind, candidate[field])
    projects = candidate.get("projects", [])
    if not isinstance(projects, list):
        raise ValueError
    for project in projects:
        add("project", project)
    return rows


def availability(profile, candidate, settings):
    base = candidate.get("availability", {})
    values = profile.get("availability", base)
    if not isinstance(values, dict) or not isinstance(base, dict):
        raise ValueError
    if base and values != base:
        raise Conflict("availability_sources_disagree")
    tracks = {}
    for track, entry in values.items():
        if not isinstance(entry, dict):
            raise ValueError
        fields = {}
        for name in ("start", "end", "duration_months", "max_hours_per_week", "max_hours_per_day"):
            if name not in entry:
                continue
            item = entry[name]
            if not isinstance(item, dict):
                raise ValueError
            if item.get("status") == "conflicted":
                raise Conflict("availability_conflict")
            if item.get("value") is not None:
                fields[name] = item["value"]
            elif item.get("status") == "verified":
                raise ValueError
        tracks[track] = fields
    for old, track, key in [
        ("summer_start", "summer_2027", "start"),
        ("summer_end", "summer_2027", "end"),
        ("remote_start", "six_month_remote", "start"),
        ("college_hours", "six_month_remote", "max_hours_per_week"),
    ]:
        if settings.get(old) in (None, ""):
            continue
        value = float(settings[old]) if old == "college_hours" else settings[old]
        record = tracks.setdefault(track, {})
        if key in record and record[key] != value:
            raise Conflict("proposed_and_approved_availability_differ")
        record[key] = value
    return [m.Window(track=k, **v) for k, v in tracks.items()]


def convert(source):
    profile = source["projection"]
    candidate = profile.get("candidate", {})
    if not isinstance(candidate, dict):
        raise ValueError
    facts = candidate_facts(candidate, digest(profile))
    old = source["preferences"]
    history = source["history"]
    if not isinstance(history, list) or len(history) > 1000:
        raise ValueError
    versions = []
    for index, item in enumerate(history, 1):
        if item.get("version") != index:
            raise Conflict("preference_sequence_conflict")
        versions.append(prefs(item["values"]))
    if history and history[-1]["values"] != old:
        raise Conflict("preference_head_conflict")
    windows = availability(profile, candidate, old)
    docs = []
    for key, item in source["documents"].items():
        if item.get("kind") != "cv":
            continue
        if (
            not re.fullmatch("[0-9a-f]{64}", key)
            or item.get("sha256") != key
            or item.get("id") != key
        ):
            raise Conflict("document_identity_conflict")
        docs.append((int(item["version"]), key))
    if len(docs) > 100 or len({v for v, k in docs}) != len(docs):
        raise Conflict("document_version_conflict")
    return (
        m.Snapshot(facts=facts, windows=windows),
        versions or [prefs(old)],
        [k for _, k in sorted(docs)],
    )


def legacy_source(s, projection):
    row = s.get(PlanningState, "operator")
    data = row.data if row else {}
    docs = data.get("assistant", {}).get("documents", {})
    if not isinstance(docs, dict):
        raise ValueError
    # Unrelated chat, saved keys, approvals, text and attachments are never copied.
    return (row.version if row else 0), {
        "projection": projection,
        "preferences": data.get("preferences", {}),
        "history": data.get("preference_versions", []),
        "documents": {
            k: {x: d.get(x) for x in ("kind", "id", "sha256", "version")}
            for k, d in docs.items()
            if d.get("kind") == "cv"
        },
    }


def counts(snap, prefs, keys):
    return {
        "facts": len(snap.facts),
        "skills": sum(f.kind == "skill" for f in snap.facts),
        "projects": sum(f.kind == "project" for f in snap.facts),
        "links": sum(map(len, associations(snap).values())),
        "windows": len(snap.windows),
        "preference_versions": len(prefs),
        "resumes": len(keys),
    }


def fingerprint(snap, prefs, keys):
    # IDs and import time are generated locally. Compare every semantic value and provenance.
    return digest(
        [
            snap.model_dump(mode="json", exclude={"facts": {"__all__": {"id", "updated_at"}}}),
            [p.model_dump(mode="json") for p in prefs],
            keys,
        ]
    )


class Backfill:
    def __init__(self, store, projection):
        if (store.owner, store.workspace) != ("operator", "operator"):
            raise Conflict("legacy_owner_required")
        self.store = store
        self.projection = deepcopy(projection or {})

    def verify(self, s, expected, totals):
        store = self.store
        snap = store.snapshot(s, 1)
        versions = [
            preference(r)
            for r in s.execute(
                store.rows(db.preferences)
                .order_by(db.preferences.c.version)
                .limit(totals["preference_versions"])
            )
        ]
        keys = [
            r.sha256
            for r in s.execute(
                store.rows(db.resumes)
                .where(db.resumes.c.source == "legacy")
                .order_by(db.resumes.c.version)
            )
        ]
        links = {
            (r.project, r.skill)
            for r in s.execute(store.rows(db.links).where(db.links.c.revision == 1))
        }
        return (
            counts(snap, versions, keys) == totals
            and fingerprint(snap, versions, keys) == expected
            and links == {(a, b) for a, items in associations(snap).items() for b in items}
        )

    def inspect(self, s):
        report = m.Migration(state="invalid", planning_version=0, source_sha256="", counts={})
        try:
            version, source = legacy_source(s, self.projection)
            report.planning_version = version
            report.source_sha256 = digest(source)
            plan = convert(source)
            report.counts = counts(*plan)
        except Conflict as exc:
            report.state = "conflict"
            report.issues = [str(exc)]
            return report, None
        except (AttributeError, KeyError, ValueError, TypeError, OverflowError):
            report.issues = ["malformed_legacy_data"]
            return report, None
        head = self.store.head(s)
        prior = s.execute(self.store.rows(db.imports)).first()
        if prior and prior.source_sha256 != report.source_sha256:
            report.state = "conflict" if head or prior.target_sha256 else "pending"
            report.issues = ["legacy_source_changed"]
        elif head:
            report.state = "conflict"
            report.issues = ["existing_profile"]
            if (
                prior
                and prior.target_sha256 == fingerprint(*plan)
                and self.verify(s, prior.target_sha256, prior.counts)
            ):
                report.state = "verified"
                report.integrity = True
                report.issues = []
        elif prior:
            report.state = "pending"
        elif any(source.values()):
            report.state = "ready"
        else:
            report.state = "empty"
        return report, plan

    def preview(self):
        with self.store.sessions() as s:
            return self.inspect(s)

    def run(self, request, *, after_checkpoint=None):
        if not request.apply:
            return self.preview()[0]
        store = self.store
        # First reserve the exact reviewed source. No profile becomes visible until the
        # complete target has been checked and committed in the second transaction.
        for phase in ("reserve", "copy"):
            with store.sessions.begin() as s:
                s.execute(text("SELECT pg_advisory_xact_lock(710051229)"))
                store.lock(s)
                report, plan = self.inspect(s)
                if not request.source_sha256 or request.source_sha256 != report.source_sha256:
                    raise Conflict("repeat_dry_run")
                if report.state == "verified":
                    return report
                if report.state not in {"ready", "pending"}:
                    raise Conflict("legacy_import_blocked")
                if phase == "reserve":
                    if report.state == "pending" and report.issues:
                        # A new dry-run fingerprint explicitly supersedes an uncommitted plan.
                        s.execute(
                            update(db.imports)
                            .where(
                                db.imports.c.workspace == store.workspace,
                                db.imports.c.target_sha256.is_(None),
                            )
                            .values(
                                planning_version=report.planning_version,
                                counts=report.counts,
                                source_sha256=report.source_sha256,
                            )
                        )
                    if report.state == "ready":
                        s.execute(
                            insert(db.imports).values(
                                workspace=store.workspace,
                                planning_version=report.planning_version,
                                counts=report.counts,
                                source_sha256=report.source_sha256,
                            )
                        )
                else:
                    store.seed(s, "legacy", *plan)
                    expected = fingerprint(*plan)
                    if not self.verify(s, expected, report.counts):
                        raise Conflict("legacy_integrity_failure")
                    s.execute(
                        update(db.imports)
                        .where(db.imports.c.workspace == store.workspace)
                        .values(target_sha256=expected)
                    )
                    report.state = "verified"
                    report.integrity = True
                    return report
            if after_checkpoint:
                after_checkpoint()
