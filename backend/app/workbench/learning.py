"""One private workspace, explicit numeric samples and an advisory temporal trial."""

from hashlib import sha256
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, model_validator

from app.campaigns.prospects import normalized_company
from app.opportunities.identity import legacy_key
from app.opportunities.search import listing_text
from app.workbench.benchmark import offline_weight
from app.workbench.common import Revision, clock, confirmed, edit
from app.workbench.constraints import POLICY, Policy
from app.workbench.discovery import monitored
from app.workbench.ranking import Spec, active_track, retrieval, tokens


class Experiment(Revision):
    action: Literal["label", "forget", "evaluate", "clear"]
    consent: bool = Field(False, strict=True)
    value: int | None = Field(None, ge=0, le=1, strict=True)
    profileVersion: int | None = Field(None, ge=1)
    spec: Spec | None = None
    key: str = Field("", max_length=128)

    @model_validator(mode="after")
    def explicit(self):
        if self.action in ("label", "evaluate") and not self.consent:
            raise ValueError("consent_required")
        if self.action in ("label", "forget") and not self.key:
            raise ValueError("listing_required")
        if self.action == "label" and (
            self.value is None or self.spec is None or "profileVersion" not in self.model_fields_set
        ):
            raise ValueError("label_context_required")
        return self


def evaluate(samples):
    rows = sorted(samples.values(), key=lambda r: r["at"])
    boundary = int(len(rows) * 0.8)
    train, test = rows[:boundary], rows[boundary:]
    info = dict(count=len(rows), applied=False)
    if len(rows) < 100:
        return dict(info, held="minimum")
    if train[-1]["at"] >= test[0]["at"]:
        return dict(info, held="time")
    if {r["group"] for r in train} & {r["group"] for r in test}:
        return dict(info, held="company")
    for name, split in (("train", train), ("test", test)):
        if {r["label"] for r in split} != {0, 1}:
            return dict(info, held=name)
    trial = offline_weight(rows)
    if trial is None:
        return dict(info, held="minimum")
    return dict(info, train=len(train), test=len(test), **trial)


def trial_report(samples):
    # Historical rows have no reliable review lineage. They can be withdrawn or relabelled.
    if len(samples) >= 100:
        for sample in samples.values():
            provenance = sample.get("provenance", {})
            if (
                provenance.get("origin") != "personal_manual_v1"
                or provenance.get("policy") != POLICY
                or "revision" not in provenance
            ):
                return dict(count=len(samples), held="provenance", applied=False)
    result = evaluate(samples)
    if "train" in result:
        split = sorted(s["at"] for s in samples.values())
        cut = result["train"]
        result.update(
            trainThrough=split[cut - 1],
            testFrom=split[cut],
            independent_review=False,
            origin="personal_manual_v1",
            policy=POLICY,
        )
    return result


def feature(jobs, spec, key, view, now, contacts=None):
    query = " ".join(spec.roles + spec.preferred + spec.required)
    if not tokens(query):
        raise HTTPException(422, "experiment_terms_required")
    policy = Policy(spec, confirmed(view), view, active_track(view), now, contacts)
    docs = {}
    group = ""
    for j in jobs:
        if j.get("source") != "manual" or any(j.get(k) for k in ("closed", "stale", "is_fixture")):
            continue
        doc = listing_text(j)
        if policy.assess(j, doc).bucket != "matches":
            continue
        identity = legacy_key(j)
        docs[identity] = doc
        if identity == key:
            group = normalized_company(j["company"])
        if len(docs) > 500:
            raise HTTPException(422, "experiment_narrow_search")
    if not group:
        raise HTTPException(409, "experiment_match_unavailable")
    index = list(docs).index(key)
    features = dict(group=sha256(group.encode()).hexdigest())
    for mode in ("keyword", "bm25"):
        scores = retrieval(list(docs.values()), query, mode)
        features[mode] = scores[index] / (max(scores) or 1)
    return features


def run(app, body):
    if getattr(app.state, "personal", False) is not True:
        raise HTTPException(403, "personal_workspace_required")
    with edit(app, body.version) as (local, session, _row):
        dataset = "relevance_trial_v1"
        samples = local.get(dataset, {})
        if body.action == "evaluate":
            return trial_report(samples)
        if body.action == "clear":
            local.pop(dataset, None)
            return dict(count=0)
        if body.action == "forget":
            samples.pop(body.key, None)
        else:
            if len(samples) >= 500 and body.key not in samples:
                raise HTTPException(422, "trial_limit")
            view = app.state.profiles.read_in(session)
            if (view.version if view else None) != body.profileVersion:
                raise HTTPException(409, "stale_profile")
            now = clock()
            from app.repositories.planning import PlanningState

            row = session.get(PlanningState, "automation-history")
            stats = feature(
                monitored(local), body.spec, body.key, view, now, row.data if row else None
            )
            samples[body.key] = dict(
                stats,
                label=body.value,
                at=now.isoformat(timespec="microseconds"),
                provenance=dict(
                    origin="personal_manual_v1", policy=POLICY, revision=body.profileVersion
                ),
            )
            local[dataset] = samples
        return dict(count=len(samples))


def install(router, app):
    if not getattr(app.state, "personal", False):
        return

    @router.post("/ranking/experiment")
    def trial(body: Experiment):
        return run(app, body)
