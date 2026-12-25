"""Bounded planning over Aurora's authenticated, local read and preview capabilities."""

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select

from app.models import IncomingCommunication
from app.workbench import dialogue, planner
from app.workbench.common import Strict

Tool = Literal[
    "search",
    "select",
    "fit",
    "compare",
    "verify",
    "clarify",
    "resolve",
    "cv",
    "enquiry",
    "contact",
    "reminders",
    "replies",
    "applications",
    "events",
    "saved",
    "profile",
    "history",
    "reviews",
    "saved_searches",
    "watchlist",
    "pause_preview",
    "rule_preview",
    "company",
    "application_preview",
    "bookmark_proposal",
    "save_proposal",
    "reminder_proposal",
    "unavailable",
]
TOTAL_SECONDS = 15
STEP_SECONDS = 10
MAX_RESULT_BYTES = 256000


class Step(Strict):
    tool: Tool
    depends: int | None = Field(None, ge=0, le=2)


class Recipe(Strict):
    request: dialogue.Request
    steps: list[Step] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def ordered(self):
        for i, step in enumerate(self.steps):
            if step.depends is not None and step.depends >= i:
                raise ValueError("invalid_dependency")
        return self


class Result(BaseModel):
    """Only a server-rendered, unchanged value may enter the next step."""

    model_config = ConfigDict(strict=True, extra="forbid")
    tool: Tool
    text: str = Field(max_length=12000)
    kind: str = Field(max_length=100)
    evidence: list[str] = Field(max_length=150)
    digest: str = Field(pattern="^[a-f0-9]{64}$")


class Cancel(Strict):
    operation: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,80}$")


@dataclass(frozen=True)
class Options:
    # Injection at application construction only. No model or remote adapter by default.
    graph: bool = False
    propose: Callable | None = None
    inspect_result: Callable | None = None
    clock: Callable = time.monotonic
    allow_proposal: bool = True


def plan(q, memory, context, job):
    low = q.casefold()
    request = dialogue.parse(q, memory)

    def single(tool):
        return Recipe(request=request, steps=[Step(tool=tool)])

    if re.fullmatch(r"(?:show )?(?:my )?(?:outreach|draft) (?:reviews|status)[?. ]*", low):
        return single("reviews")
    if context and context.kind == "application":
        return single("applications")
    if re.search(r"\b(bookmark|save (?:this |the )?(?:role|opportunity))\b", low):
        dependent = ["bookmark_proposal"]
    elif re.search(r"\bsave (?:this |the )?search\b", low):
        return single("save_proposal")
    elif re.search(r"\b(add|set|change|create|cancel|delete|move|update)\b.*\breminder", low):
        return single("reminder_proposal")
    elif (desk := planner.desk_tool(low)) == "contact":
        dependent = ["contact"]
    elif desk:
        return single(desk)
    elif request.action == "fit" and low.startswith(
        ("prepare my application", "prepare an application", "application preparation")
    ):
        dependent = ["application_preview"]
    elif re.search(r"\b(company details|this company|that company)\b", low):
        dependent = ["company"]
    elif re.search(r"\b(conversation history|chat history|previous questions)\b", low):
        return single("history")
    elif request.action == "preview":
        dependent = (["cv"] if request.cv else []) + (["enquiry"] if request.enquiry else [])
    elif request.action != "other":
        return single(request.action)
    elif "saved" in low:
        return single("saved")
    elif re.search("interview|deadline|assessment|calendar", low):
        return single("events")
    elif "application" in low:
        return single("applications")
    elif "profile" in low or context and context.kind == "profile":
        return single("profile")
    elif job:
        request = dialogue.Request(action="fit")
        return single("fit")
    else:
        return single("unavailable")
    if request.action == "clarify":
        return single("clarify")
    return Recipe(
        request=request, steps=[Step(tool="resolve"), *(Step(tool=t, depends=0) for t in dependent)]
    )


def binding(owner, job, view, resume, answer):
    return planner.fingerprint(
        [
            owner,
            planner.fingerprint(job),
            getattr(view, "version", None),
            resume,
            answer["aurora_context"],
            answer["text"],
            answer["aurora_rows"],
            answer.get("aurora_draft"),
            answer.get("attachment"),
        ]
    )


def validate_replay(owner, previous, data, records, view):
    turn = previous["result"].get("id")
    item = next((x for x in data.get("chat", []) if x.get("id") == turn), None)
    if not item or not (seal := item["answer"].get("preview_seal")):
        return
    a = item["answer"]
    job, _ = records.locate(a["aurora_context"]["key"])
    if not job or seal != binding(owner, job, view, resume_version(view, data), a):
        raise HTTPException(409, "preview_changed")


def resume_version(view, data):
    if view:
        return next((r.version for r in view.resumes if r.document_id == data.get("base_id")), None)


def replies(session, data, reply):
    latest = (data.get("operational_reports") or [{}])[-1]
    coverage = latest.get("monitoring") or {}
    rows = session.execute(
        select(IncomingCommunication.received_at, IncomingCommunication.id)
        .order_by(IncomingCommunication.received_at.desc())
        .limit(20)
    )
    return reply(
        "Recorded incoming communications only. Monitoring "
        + str(coverage.get("status", "disconnected"))
        + " · through "
        + str(latest.get("at") or "unknown")
        + ". Reply status is unknown outside recorded coverage.",
        rows=[["Received", at.isoformat(), key] for at, key in rows],
        source="Local communication ledger",
    )


def encoded(value):
    return json.dumps(value, ensure_ascii=False, default=str, allow_nan=False).encode()


class Execution:
    def __init__(
        self,
        *,
        q,
        context,
        job,
        records,
        view,
        memory,
        now,
        turn,
        overview,
        local,
        answer,
        reply,
        history,
        workspace,
        mail,
        options,
        cancelled,
        owner,
        contacts=None,
    ):
        self.q = q
        self.job = job
        self.records = records
        self.view = view
        self.memory = memory
        self.now = now
        self.turn = turn
        self.overview = overview
        self.local = local
        self.answer = answer
        self.reply = reply
        self.history = history
        self.workspace = workspace
        self.mail = mail
        self.contacts = contacts
        self.options = options
        self.cancelled = cancelled
        self.owner = owner
        self.clock = options.clock
        self.start = self.clock()
        self.steps = []
        self.validated = []
        self.output = None
        self.fallback = None
        self.usage = dict(calls=0, input_bytes=0, output_bytes=0, cost=0)
        self.allowed = plan(q, memory, context, job)
        self.recipe = self.allowed
        self.status = "running"
        self.proposed = None
        self.mode = "deterministic"

    def guard(self):
        from app.dashboard.ownership import revalidate

        revalidate(self.owner)
        if self.cancelled.is_set():
            raise HTTPException(409, "turn_cancelled")
        if self.clock() - self.start > TOTAL_SECONDS:
            raise HTTPException(408, "turn_timeout")

    def propose(self, state):
        self.guard()
        if self.options.propose:
            if not self.options.allow_proposal:
                self.fallback = "quota"
            else:
                # No profile, history, IDs, raw prompt or generated execution authority.
                sample = self.allowed.model_dump_json()
                if len(sample.encode()) > 4096:
                    self.fallback = "input_limit"
                else:
                    self.usage.update(calls=1, input_bytes=len(sample.encode()))
                    started = self.clock()
                    try:
                        proposal = self.options.propose(sample)
                    except (OSError, TimeoutError, RuntimeError):
                        self.fallback = "provider_unavailable"
                    else:
                        if (
                            not isinstance(proposal, str)
                            or len(proposal) > 4096
                            or re.search(r"[\ud800-\udfff]", proposal)
                        ):
                            self.fallback = "invalid_proposal"
                        else:
                            self.usage["output_bytes"] = len(proposal.encode())
                            if self.usage["output_bytes"] <= 4096:
                                self.proposed = proposal
                            else:
                                self.fallback = "output_limit"
                    if self.clock() - started > 2:
                        self.proposed = None
                        self.fallback = "proposal_timeout"
        return {"phase": "proposed"}

    def validate(self, state):
        self.guard()
        if self.proposed is not None:
            try:
                candidate = Recipe.model_validate_json(self.proposed)
                if candidate != self.allowed:
                    raise ValueError("out_of_scope")
                self.recipe = candidate
            except (ValidationError, ValueError):
                self.fallback = "invalid_proposal"
        return {"phase": "validated"}

    def dispatch(self, step):
        tool = step.tool
        req = self.recipe.request
        if step.depends is not None:
            result = self.validated[step.depends]
            ref = self.memory.selected
            if result.tool != "resolve" or not ref or result.evidence != [ref.key]:
                raise HTTPException(409, "invalid_target")
            job, error = dialogue.bind(ref, self.records)
            if error:
                return self.reply(error, "Clarification")
            if tool == "company":
                return self.reply(
                    "Employer as recorded in the selected listing.",
                    rows=[
                        ["Employer", job["company"]],
                        ["Role", job["title"]],
                        ["Location", job.get("location") or "Unknown"],
                        ["Recorded", ref.date or "Unknown"],
                    ],
                    source="Listing evidence",
                )
            if tool == "application_preview":
                self.answer.update(handoff="applications", binding=None)
                return self.reply(
                    "Application preparation only. " + result.text,
                    "Recommendation",
                    self.output["aurora_rows"],
                    "Listing and profile evidence",
                )
            if tool == "bookmark_proposal":
                self.answer["handoff"] = "discover"
                return self.reply(
                    "Review this role in Discover and choose Save. Nothing changed.", "Proposal"
                )
            if tool == "contact":
                return planner.tool_reply(self.q, self.local, job, self.answer, self.reply)
            if tool not in ("cv", "enquiry"):
                raise HTTPException(409, "unknown_dependency")
            part = req.model_copy(update={"cv": tool == "cv", "enquiry": tool == "enquiry"})
            return dialogue.preview(
                job, ref, self.view, self.now, part, self.overview, self.answer, self.reply
            )
        if tool in ("search", "compare", "fit", "select", "verify", "clarify", "resolve"):
            if tool == "resolve" and req.action != "preview":
                req = req.model_copy(update={"action": "select"})
            return dialogue.respond(
                req,
                self.memory,
                self.records,
                self.job,
                self.view,
                self.now,
                self.turn,
                self.answer,
                self.reply,
                self.overview,
                resolve_only=tool == "resolve",
                contacts=self.contacts,
            )
        if tool == "reviews":
            from app.workbench.drafts import pending_reviews
            from app.workbench.review import enabled, reviews, tracking

            tracked = [
                [v["company"], tracking(v), v["status"]]
                for v in reviews(self.local).values()
                if enabled() and v.get("accepted") and v.get("simulation")
            ]
            active = pending_reviews(self.local)
            self.answer["handoff"] = "desk"
            return self.reply(
                f"{len(active)} pending desk reviews.",
                rows=[
                    *tracked,
                    *[
                        [v["company"], v["subject"], v["status"]]
                        for v in list(active.values())[:20]
                    ],
                ][:20],
            )
        if tool == "history":
            return self.reply(
                "Earlier turns in this conversation.",
                rows=[
                    [v["question"][:160], v.get("answer", {}).get("checked_at")]
                    for v in self.history[-10:]
                ],
            )
        if tool == "replies":
            return self.mail(self.reply)
        if tool == "reminder_proposal":
            self.answer["handoff"] = "desk"
            return self.reply(
                "Review the reminder in Review desk. No reminder changed.", "Proposal"
            )
        if tool == "save_proposal":
            if not self.memory.search:
                return self.reply("Which search? Run a search first.", "Clarification")
            self.answer["handoff"] = "desk"
            return self.reply(
                "Review the active filters in Review desk before saving. No search was saved.",
                "Proposal",
            )
        if tool in ("saved_searches", "watchlist", "pause_preview", "rule_preview", "reminders"):
            self.answer["handoff"] = "desk"
            response = planner.tool_reply(self.q, self.local, self.job, self.answer, self.reply)
            if response["local_tool"]["tool"] == "clarify_rule":
                response["aurora_kind"] = "Clarification"
            return response
        if tool in ("events", "applications", "saved", "profile"):
            self.answer["handoff"] = {
                "events": "calendar",
                "applications": "applications",
                "saved": "saved",
                "profile": "profile",
            }[tool]
            return self.workspace(tool)
        return self.reply(
            "Live AI is disabled. Ask about a listing, profile or local records.",
            "Provider unavailable",
        )

    def run_step(self, state):
        self.guard()
        i = len(self.steps)
        step = self.recipe.steps[i]
        if step != self.allowed.steps[i] or self.recipe.request != self.allowed.request:
            raise HTTPException(409, "plan_changed")
        started = self.clock()
        value = self.dispatch(step)
        status = "complete"
        self.guard()
        try:
            if not value or len(encoded(value)) > MAX_RESULT_BYTES:
                raise ValueError("result_limit")
            expected = Result(
                tool=step.tool,
                kind=value["aurora_kind"],
                text=value["text"],
                evidence=[s["key"] for s in value.get("sources", [])],
                digest=planner.fingerprint(value),
            )
            if self.options.inspect_result:
                candidate = Result.model_validate(
                    self.options.inspect_result(expected.model_dump())
                )
                if candidate != expected:
                    raise ValueError("unsupported_claim")
            if value["external_action"] is not False:
                raise ValueError("invalid_effect")
        except (ValueError, TypeError, KeyError):
            self.fallback = "invalid_result"
            self.status = "blocked"
            status = "invalid"
        else:
            self.validated.append(expected)
            status = {
                "Clarification": "clarify",
                "Blocked": "blocked",
                "Provider unavailable": "unavailable",
            }.get(expected.kind, "complete")
            if step.tool == "enquiry" and self.output and "binding" in self.output:
                value["text"] = self.output["text"] + "\n" + value["text"]
                value["aurora_rows"] = self.output["aurora_rows"]
                if status != "complete":
                    value["aurora_kind"] = "Recommendation"
                    self.status = "partial"
            self.output = value
            if self.status == "running" and (
                status != "complete" or i + 1 == len(self.recipe.steps)
            ):
                self.status = status
        self.guard()
        elapsed = self.clock() - started
        if elapsed > STEP_SECONDS:
            raise HTTPException(408, "tool_timeout")
        self.steps.append(dict(tool=step.tool, status=status, ms=round(elapsed * 1000)))
        return {"phase": self.status, "count": i + 1}

    def finish(self):
        self.guard()
        if self.status == "running":
            raise HTTPException(409, "incomplete_plan")
        for step in self.recipe.steps[len(self.steps) :]:
            self.steps.append(dict(tool=step.tool, status="skipped", ms=0))
        if self.fallback == "invalid_result":
            # Do not surface even partly validated fields via the reply closure.
            raise HTTPException(409, "unsupported_tool_result")
        value = self.output
        if "binding" in value:
            job, error = dialogue.bind(self.memory.selected, self.records)
            if error:
                raise HTTPException(409, "preview_changed")
            value["binding"] = value["preview_seal"] = binding(
                self.owner, job, self.view, self.overview.get("activeResume"), value
            )
        if len(encoded(value)) > MAX_RESULT_BYTES:
            raise HTTPException(409, "result_too_large")
        value["steps"] = [dict(tool=s["tool"], status=s["status"]) for s in self.steps]
        value["outcome"] = self.status
        value["local_tool"] = dict(
            correlation=self.turn,
            steps=self.steps,
            evidence=[planner.fingerprint(k)[:16] for r in self.validated for k in r.evidence],
            provider=self.mode,
            outcome=self.status,
            ms=round((self.clock() - self.start) * 1000),
            fallback=self.fallback,
            usage=self.usage,
        )
        return value

    def invoke(self, graph):
        try:
            return self._run(graph)
        except (HTTPException, PermissionError) as exc:
            # A rollback also removes the turn. No exception text or request data in telemetry.
            logging.getLogger(__name__).info(
                "turn=%s provider=%s tool=%s status=%s ms=%d fallback=%s calls=%d",
                self.turn,
                self.mode,
                self.recipe.steps[min(len(self.steps), len(self.recipe.steps) - 1)].tool,
                getattr(exc, "status_code", 401),
                (self.clock() - self.start) * 1000,
                self.fallback,
                self.usage["calls"],
            )
            raise

    def _run(self, graph):
        if graph:
            try:
                from langgraph.graph import END, START, StateGraph
            except ImportError:
                self.fallback = "graph_unavailable"
            else:
                self.mode = "langgraph"
                builder = StateGraph(dict)
                builder.add_node("propose", self.propose)
                builder.add_node("validate", self.validate)
                builder.add_node("execute", self.run_step)
                builder.add_edge(START, "propose")
                builder.add_edge("propose", "validate")
                builder.add_edge("validate", "execute")
                builder.add_conditional_edges(
                    "execute", lambda s: "execute" if s["phase"] == "running" else END
                )
                builder.compile().invoke({}, {"recursion_limit": 8})
                return self.finish()
        self.propose({})
        self.validate({})
        for _ in self.recipe.steps:
            self.run_step({})
            if self.status != "running":
                break
        return self.finish()
