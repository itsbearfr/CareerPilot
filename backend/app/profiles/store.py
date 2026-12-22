"""Append-only profile snapshots with a single optimistic head per owned workspace."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.applications.domain import digest
from app.profiles import schema_v1 as db
from app.profiles import schemas as m


class Conflict(ValueError):
    """Only constant error codes may cross the HTTP boundary."""


def normalized(value):
    return " ".join(value.casefold().split())


def fact(claim, source="user", *, reference=None, quote=None, replaces=None, verified=False):
    return m.Fact(
        **claim.model_dump(),
        id=str(uuid4()),
        source=source,
        status="verified" if verified else "proposed",
        normalized=normalized(claim.value),
        reference=reference,
        quote=quote,
        replaces=replaces,
        updated_at=datetime.now(UTC),
    )


def active(f):
    return f.status in {"confirmed", "verified"}


def associations(snapshot):
    skills = {f.normalized: f.id for f in snapshot.facts if f.kind == "skill" and active(f)}
    return {
        f.id: sorted(
            {skills[normalized(t)] for t in f.project.technologies if normalized(t) in skills}
        )
        for f in snapshot.facts
        if f.kind == "project" and f.project and active(f)
    }


def completeness(snapshot, prefs):
    kinds = {f.kind for f in snapshot.facts if active(f)}
    required = {"full_name", "education", "skill"}
    missing = sorted(required - kinds)
    if not any(w.confirmed for w in snapshot.windows):
        missing.append("confirmed_availability")
    if not prefs.target_roles:
        missing.append("target_roles")
    return m.Completeness(
        percent=100 - 20 * len(missing),
        missing=missing,
        pending=sum(f.status == "proposed" for f in snapshot.facts),
    )


def demo():
    claims = [
        m.Claim(kind="full_name", value="Alex Example"),
        m.Claim(kind="education", value="Example Institute, Computer Science"),
        m.Claim(kind="graduation_year", value="2028"),
        m.Claim(kind="skill", value="Python", category="Language"),
        m.Claim(
            kind="project",
            value="Demo text classifier",
            project=m.Project(technologies=["Python"], domain="NLP"),
        ),
    ]
    return (
        m.Snapshot(
            facts=[fact(c, "demo") for c in claims],
            windows=[m.Window(track="summer_2027", duration_months=3)],
        ),
        m.Preferences(target_roles=["AI Engineering"], modes=["remote"]),
    )


PAY = {"amount", "currency", "period", "paid_only", "unknown_pay"}
DETAIL = {"project", "reference", "quote", "replaces"}


def preference(row):
    return m.Preferences(**row.criteria, **{k: getattr(row, k) for k in PAY})


class Profiles:
    def __init__(self, sessions, *, owner="operator", workspace="operator"):
        # Bound at composition time, never copied from a request.
        self.sessions, self.owner, self.workspace = sessions, owner, workspace

    def rows(self, t):
        return select(t).where(t.c.workspace == self.workspace)

    def lock(self, s):
        s.execute(
            pg_insert(db.workspaces)
            .values(workspace=self.workspace, owner=self.owner)
            .on_conflict_do_nothing()
        )
        row = s.execute(self.rows(db.workspaces).with_for_update()).first()
        if not row or row.owner != self.owner:
            raise Conflict("profile_owner_mismatch")

    def head(self, s):
        w = s.execute(self.rows(db.workspaces)).first()
        if w and w.owner != self.owner:
            raise Conflict("profile_owner_mismatch")
        return s.execute(self.rows(db.profiles)).first()

    def snapshot(self, s, revision):
        def records(t):
            return self.rows(t).where(t.c.revision == revision)

        version = s.execute(records(db.versions)).first()
        if not version:
            raise Conflict("unknown_revision")
        facts = [
            m.Fact(
                **{
                    k: v
                    for k, v in r.items()
                    if k not in {"workspace", "revision", "position", "metadata"}
                },
                **r["metadata"],
            )
            for r in s.execute(records(db.facts).order_by(db.facts.c.position)).mappings()
        ]
        windows = [
            m.Window(**{k: r[k] for k in m.Window.model_fields})
            for r in s.execute(records(db.windows).order_by(db.windows.c.position)).mappings()
        ]
        result = m.Snapshot(timezone=version.timezone, facts=facts, windows=windows)
        if digest(result.model_dump(mode="json")) != version.fingerprint:
            raise Conflict("profile_integrity")
        return result

    def save(self, s, revision, snapshot, reason):
        key = {"workspace": self.workspace, "revision": revision}
        s.execute(
            insert(db.versions).values(
                **key,
                reason=reason,
                timezone=snapshot.timezone,
                fingerprint=digest(snapshot.model_dump(mode="json")),
            )
        )
        for table, rows in [
            (
                db.facts,
                [
                    dict(
                        **key,
                        position=i,
                        **f.model_dump(exclude=DETAIL),
                        metadata=f.model_dump(mode="json", include=DETAIL),
                    )
                    for i, f in enumerate(snapshot.facts)
                ],
            ),
            (
                db.links,
                [
                    dict(**key, project=p, skill=k)
                    for p, skills in associations(snapshot).items()
                    for k in skills
                ],
            ),
            (
                db.windows,
                [dict(**key, position=i, **w.model_dump()) for i, w in enumerate(snapshot.windows)],
            ),
        ]:
            if rows:
                s.execute(insert(table), rows)

    def save_preferences(self, s, version, prefs):
        s.execute(
            insert(db.preferences).values(
                workspace=self.workspace,
                version=version,
                **prefs.model_dump(include=PAY),
                criteria=prefs.model_dump(mode="json", exclude=PAY),
            )
        )

    def add_resume(self, s, number, key, source):
        s.execute(
            insert(db.resumes).values(
                workspace=self.workspace, version=number, document_id=key, sha256=key, source=source
            )
        )

    def seed(self, s, origin, snapshot, preferences, documents=()):
        if self.head(s):
            raise Conflict("profile_exists")
        s.execute(
            insert(db.profiles).values(
                workspace=self.workspace,
                origin=origin,
                version=1,
                revision=1,
                preference_version=len(preferences),
                completed=False,
                step="start" if origin == "resume" else "personal",
                updated_at=datetime.now(UTC),
            )
        )
        self.save(s, 1, snapshot, origin)
        for i, prefs in enumerate(preferences, 1):
            self.save_preferences(s, i, prefs)
        for i, key in enumerate(documents, 1):
            self.add_resume(s, i, key, "legacy")

    def create(self, body):
        snapshot, prefs = demo() if body.mode == "demo" else (m.Snapshot(), m.Preferences())
        snapshot.timezone = body.timezone
        with self.sessions.begin() as s:
            self.lock(s)
            if s.execute(self.rows(db.imports)).first():
                raise Conflict("legacy_import_reserved")
            self.seed(s, body.mode, snapshot, [prefs])
            return self.read_in(s)

    def read_in(self, s):
        head = self.head(s)
        if not head:
            return None
        snap = self.snapshot(s, head.revision)
        prefs = preference(
            s.execute(
                self.rows(db.preferences).where(db.preferences.c.version == head.preference_version)
            ).one()
        )
        docs = s.execute(self.rows(db.resumes).order_by(db.resumes.c.version)).all()
        return m.View(
            **snap.model_dump(),
            preferences=prefs,
            version=head.version,
            revision=head.revision,
            preference_version=head.preference_version,
            onboarding=m.Progress(step=head.step, completed=head.completed, origin=head.origin),
            associations=associations(snap),
            completeness=completeness(snap, prefs),
            resumes=[m.Resume.model_validate(row, from_attributes=True) for row in docs],
        )

    def read(self):
        with self.sessions() as s:
            # Use a consistent head for all related reads, including resume metadata.
            s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            return self.read_in(s)

    def history(self, *, preferences=False):
        with self.sessions() as s:
            if not self.head(s):
                return []
            if preferences:
                return [
                    m.PreferenceVersion(
                        version=r.version, preferences=preference(r), created_at=r.created_at
                    )
                    for r in s.execute(
                        self.rows(db.preferences).order_by(db.preferences.c.version.desc())
                    )
                ]
            return [
                m.Version.model_validate(row, from_attributes=True)
                for row in s.execute(self.rows(db.versions).order_by(db.versions.c.revision.desc()))
            ]

    def compare(self, first, second):
        with self.sessions() as s:
            if not self.head(s):
                raise Conflict("profile_missing")
            a, b = self.snapshot(s, first), self.snapshot(s, second)
            return m.Comparison(
                before=a,
                after=b,
                removed=[f for f in a.facts if f not in b.facts],
                added=[f for f in b.facts if f not in a.facts],
            )

    def change(self, body, *, upload=None, amend=None):
        with self.sessions.begin() as s:
            if upload is not None or amend is not None:
                # Same lock order as the importer. File parsing already finished.
                from app.repositories.planning import state

                state(s)
            self.lock(s)
            view = self.read_in(s)
            if not view or view.version != body.expected_version:
                raise Conflict("stale_profile_reload")
            changes = dict(version=view.version + 1, updated_at=datetime.now(UTC))
            if isinstance(body, m.SetPreferences):
                changes["preference_version"] = view.preference_version + 1
                self.save_preferences(s, changes["preference_version"], body.preferences)
            elif isinstance(body, m.Advance):
                done = body.step == "complete"
                if done and (not body.confirm or view.completeness.pending):
                    raise Conflict("review_pending_facts")
                changes.update(step=body.step, completed=done or view.onboarding.completed)
            else:
                snap = m.Snapshot(**view.model_dump(include=set(m.Snapshot.model_fields)))
                reason = type(body).__name__
                if amend is not None:
                    amend(s, view, snap)
                    reason = "evidence_review"
                elif upload is not None:
                    key, proposals = upload(s, view)
                    if any(r.sha256 == key for r in view.resumes):
                        return view
                    if len(view.resumes) >= 100:
                        raise Conflict("resume_limit")
                    self.add_resume(s, len(view.resumes) + 1, key, "upload")
                    snap.facts.extend(proposals)
                    reason = "resume"
                    changes.update(step="review", completed=False)
                elif isinstance(body, m.Restore):
                    snap = self.snapshot(s, body.revision)
                    reason = f"restore_{body.revision}"
                elif isinstance(body, m.SetWindows):
                    snap.windows = body.windows
                elif isinstance(body, m.Edit):
                    propose(snap, body)
                elif isinstance(body, m.Review):
                    review(snap, body)
                else:
                    raise Conflict("invalid_profile_action")
                if len(snap.facts) > 300:
                    raise Conflict("fact_limit")
                changes["revision"] = view.revision + 1
                self.save(s, changes["revision"], snap, reason)
            s.execute(
                update(db.profiles)
                .where(db.profiles.c.workspace == self.workspace)
                .values(**changes)
            )
            return self.read_in(s)


SINGLE = {"full_name", "graduation_year", "contact_email", "residence_country"}


def propose(snapshot, body):
    if not body.timezone and not body.claims:
        raise Conflict("empty_change")
    if body.replaces:
        old = next((f for f in snapshot.facts if f.id == body.replaces and active(f)), None)
        if not old or len(body.claims) != 1 or old.kind != body.claims[0].kind:
            raise Conflict("invalid_replacement")
    snapshot.timezone = body.timezone or snapshot.timezone
    for claim in body.claims:
        snapshot.facts.append(fact(claim, replaces=body.replaces))


def review(snapshot, body):
    for d in body.decisions:
        current = next((f for f in snapshot.facts if f.id == d.id and f.status == "proposed"), None)
        if not current:
            raise Conflict("proposal_unavailable")
        now = datetime.now(UTC)
        current.updated_at = now
        if d.correction:
            if d.action != "confirm" or d.correction.kind != current.kind:
                raise Conflict("invalid_correction")
            current.status = "rejected"
            current = fact(d.correction, reference=current.id, replaces=current.replaces)
            snapshot.facts.append(current)
        if d.action == "reject":
            current.status = "rejected"
            continue
        if current.replaces and not any(
            active(f) and f.id == current.replaces for f in snapshot.facts
        ):
            raise Conflict("replacement_stale")
        for f in snapshot.facts:
            if not active(f) or f.kind != current.kind:
                continue
            if f.id == current.replaces:
                f.status = "superseded"
                f.updated_at = now
            elif f.kind in SINGLE or f.normalized == current.normalized:
                raise Conflict("explicit_replacement_required")
        current.status = "confirmed"
