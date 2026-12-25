"""Local projections of the shared conversation log. No provider or execution calls."""

import json
import os
import re
from datetime import UTC, datetime
from threading import Event, Lock
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.assistant import conversation, intents, retrieval
from app.assistant.service import Workspace
from app.opportunities.identity import legacy_key
from app.opportunities.projections import project_catalog
from app.opportunities.search import matching_for
from app.profiles.store import active
from app.repositories.planning import state
from app.workbench import dialogue, planner, recipe, tools
from app.workbench.planner import fingerprint


class Context(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["role", "application", "profile"]
    key: str = Field(min_length=1, max_length=100)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    thread: str = Field(pattern="^(legacy|[a-zA-Z0-9_-]{16,100})$")
    version: int = Field(ge=1)
    profileVersion: int | None = Field(ge=1)
    action: Literal["ask", "rename", "delete"] = "ask"
    text: str = Field(min_length=1, max_length=3000)
    context: Context | None = None
    operation: str | None = Field(None, pattern=r"^[a-zA-Z0-9_-]{16,80}$")
    clear: bool = False
    automation: recipe.Schedule | None = None


def history_kind(answer):
    status = (answer.get("outreach_action") or {}).get("status")
    return {
        "preview": "Proposed action · Approval required",
        "completed": "Completed request",
        "authorized": "Authorized execution",
        "failed": "Failed action",
        "held": "Held",
        "reconciliation_required": "Uncertain · Check before retrying",
    }.get(status, "History")


def transcript(data, catalog):
    turns = []
    jobs = {j["application_url"]: j for j in catalog}
    current = {legacy_key(j): j for j in catalog}
    for turn in data.get("chat", [])[-60:]:
        a = turn.get("answer", {})
        if a.get("automation") and not recipe.enabled():
            a = {k: v for k, v in a.items() if k not in {"handoff", "automation"}}
        updates = []
        # Preserve the answer as seen. Only annotate references from the same workspace.
        if current:
            refs = dict(a.get("local_selection", []))
            for source in a.get("sources", []):
                if source.get("stamp"):
                    refs[source["key"]] = source["stamp"]
            for identity, stamp in refs.items():
                latest = current.get(identity)
                if latest and fingerprint(latest) != stamp:
                    updates.append(dict(key=identity, title=latest["title"]))
        key = turn.get("conversation_id", "legacy")
        ref = a.get("aurora_context")
        job = jobs.get(a.get("context_id"))
        if not ref and job:
            ref = dict(
                kind="role", key=legacy_key(job), label=job["title"] + " · " + job["company"]
            )
        turns.append(
            dict(
                thread=key,
                id=turn.get("id"),
                **{
                    field: a[field]
                    for field in (
                        "groups",
                        "filters",
                        "sources",
                        "binding",
                        "profileEvidence",
                        "profileVersion",
                        "totals",
                        "origin",
                        "page",
                        "steps",
                        "outcome",
                        "handoff",
                        "automation",
                    )
                    if field in a
                },
                question=turn.get("question", ""),
                text=a.get("text") or "See original conversation for details.",
                at=a.get("checked_at"),
                kind=a.get("aurora_kind") or history_kind(a),
                context=ref,
                local=a.get("mode") == "aurora_local",
                draft=a.get("aurora_draft"),
                rows=a.get("aurora_rows", []),
                **({"updates": updates} if updates else {}),
                roleKeys=[k for k, _ in a.get("local_selection", []) if isinstance(k, str)],
                source=a.get("aurora_source"),
            )
        )
    return dict(turns=turns, titles=data.get("aurora_titles", {}))


def frames(text, receipt, owner, verify):
    """Bound output and grant checks. Never stream proposals or tool arguments."""
    step = max(12, (len(text) + 15) // 16)
    try:
        for offset in range(0, len(text), step):
            verify(owner)
            yield json.dumps({"delta": text[offset : offset + step]}, ensure_ascii=False) + "\n"
        verify(owner)
        yield json.dumps({"result": receipt}) + "\n"
    except PermissionError:
        # A truncated stream has no final receipt. Clients must check durable history.
        return


def install(router, app, overview, catalogue):
    @router.get("/assistant")
    def read():
        data = app.state.assistant.read()
        legacy = any(
            t.get("answer", {}).get("context_id") and not t["answer"].get("aurora_context")
            for t in data.get("chat", [])[-60:]
        )
        tracked = getattr(app.state, "boards", None) and any(
            t.get("answer", {}).get("local_selection") or t.get("answer", {}).get("sources")
            for t in data.get("chat", [])[-60:]
        )
        return transcript(data, catalogue(app) if legacy or tracked else [])

    @router.get("/assistant/evidence")
    def evidence(turn: str, key: str):
        from app.repositories.planning import PlanningState

        with app.state.sessions.begin() as s:
            row = s.get(PlanningState, "operator")
            data = row.data if row else {}
            item = next(
                (t for t in data.get("assistant", {}).get("chat", []) if t.get("id") == turn), None
            )
            proof = (
                next((e for e in item["answer"].get("sources", []) if e["key"] == key), None)
                if item
                else None
            )
            if not proof:
                raise HTTPException(404, "reference_unavailable")
            records = dialogue.Records(app, lambda: catalogue(app, data, s))
            job, _ = records.locate(key)
            if not job or fingerprint(job) != proof["stamp"]:
                raise HTTPException(409, "listing_changed")
            return dict(
                title=job["title"],
                company=job["company"],
                location=job.get("location"),
                description=(job.get("description") or "")[:2400],
                skills=job.get("required_skills", [])[:24],
                pay=dialogue.pay_label(job),
                at=proof["at"],
                revision=proof["revision"],
            )

    pending = {}
    lock = Lock()

    @router.post("/assistant/cancel")
    def cancel(body: tools.Cancel):
        from app.dashboard.ownership import revalidate

        with lock:
            event = pending.get((revalidate(), body.operation))
            if event:
                event.set()
            return {"active": bool(event)}

    @router.post("/assistant")
    def change(body: Command, request: Request):
        from app.dashboard.ownership import revalidate

        owner = revalidate()
        event = Event()
        key = (owner, body.operation)
        if not body.operation or body.action != "ask":
            return process(body, owner, event)
        with lock:
            if key in pending:
                raise HTTPException(409, "operation_pending")
            pending[key] = event
        try:
            receipt = process(body, owner, event)
            if request.headers.get("accept") != "application/x-ndjson":
                return receipt
            # process() returns only after commit or a validated operation replay.
            revalidate(owner)
            item = next(
                (
                    turn
                    for turn in read()["turns"]
                    if turn.get("id") == receipt.get("id") and turn["thread"] == body.thread
                ),
                None,
            )
            if not item or not item["local"]:
                raise HTTPException(409, "turn_unavailable")
            text = item["text"]
            if not isinstance(text, str) or len(text) > 16384:
                # Keep large answers in authenticated history. Never truncate a claim.
                text = ""
            return StreamingResponse(
                frames(text, receipt, owner, revalidate),
                media_type="application/x-ndjson",
                headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            )
        finally:
            with lock:
                pending.pop(key, None)

    def process(body, owner, event):
        enabled = os.getenv("CAREERPILOT_AURORA_CONVERSATION", "1") != "0"
        turn = str(uuid4())
        # Preserve the receipt hash of earlier R6 clients without the optional field.
        digest = fingerprint(
            body.model_dump(exclude={"automation"} if body.automation is None else set())
        )
        snapshot = overview() if body.action == "ask" and not enabled else None
        with app.state.sessions.begin() as s:
            row = state(s)
            receipts = row.data.get("assistant", {}).get("turn_receipts", [])
            previous = next((r for r in receipts if r["operation"] == body.operation), None)
            if previous:
                if previous["digest"] != digest:
                    raise HTTPException(409, "operation_conflict")
                tools.validate_replay(
                    owner,
                    previous,
                    row.data.get("assistant", {}),
                    dialogue.Records(app, lambda: catalogue(app, row.data, s)),
                    app.state.profiles.read_in(s),
                )
                return previous["result"]
            view = app.state.profiles.read_in(s)
            if view and view.onboarding.origin == "demo":
                view = None
            if (
                row.version != body.version
                or (view.version if view else None) != body.profileVersion
                or (
                    snapshot
                    and (
                        snapshot["version"] != body.version
                        or snapshot["profileVersion"] != body.profileVersion
                    )
                )
            ):
                raise HTTPException(409, "reload_conversation")

            def update(data):
                if body.action != "ask" and not conversation.history(data, body.thread):
                    raise HTTPException(409, "missing_thread")
                if body.action == "delete":
                    if any(
                        t.get("answer", {}).get("mode") != "aurora_local"
                        for t in data.get("chat", [])
                        if t.get("conversation_id", "legacy") == body.thread
                    ):
                        raise HTTPException(409, "legacy_history_preserved")
                    data["chat"] = [
                        t for t in data["chat"] if t.get("conversation_id", "legacy") != body.thread
                    ]
                    data.get("aurora_titles", {}).pop(body.thread, None)
                elif body.action == "rename":
                    if not body.text.strip() or len(body.text) > 80:
                        raise HTTPException(422, "title_required")
                    data.setdefault("aurora_titles", {})[body.thread] = body.text.strip()
                else:
                    access = getattr(app.state, "boards", None)
                    pilot_status = None
                    if access and access.pilot:
                        from app.repositories.planning import PlanningState
                        from app.workbench.boards import PILOT_ID, slot

                        board = s.get(PlanningState, slot(access.sources[PILOT_ID]))
                        pilot_status = board.data["last"]["status"] if board else "never checked"
                    memory = dialogue.Memory.model_validate(
                        data.get("dialogues", {}).get(body.thread, {})
                    )
                    if body.clear:
                        memory.selected = None
                    records = dialogue.Records(app, lambda: catalogue(app, row.data, s))
                    summary = snapshot
                    if enabled:
                        from app.dashboard.aurora_data import activity, cases
                        from app.workbench.ranking import active_track

                        summary = dict(
                            saved=row.data.get("saved", []),
                            track=active_track(view),
                            activeResume=tools.resume_version(view, data),
                        )
                        if (body.context and body.context.kind == "application") or re.search(
                            "application|interview|deadline|assessment|calendar", body.text, re.I
                        ):
                            from app.workbench import agenda as diary

                            zone = (view.timezone if view else None) or "UTC"
                            summary.update(
                                activity(row.data, cases(s), datetime.now(UTC), ZoneInfo(zone)),
                                timezone=zone,
                            )
                            if diary.enabled():
                                diary.project(
                                    summary,
                                    row.data,
                                    catalogue(app, row.data, s),
                                    diary.now_for(app),
                                    ZoneInfo(zone),
                                )
                    from app.workbench import reporting

                    if reporting.enabled() and re.search(
                        "analytics|enquiries|replies|response rate", body.text, re.I
                    ):
                        summary["outcomes"] = reporting.latest(
                            app, s, row.data, view, catalogue(app, row.data, s)
                        )
                    from app.repositories.planning import PlanningState

                    contact_row = s.get(PlanningState, "automation-history")
                    contacts = contact_row.data if contact_row else None
                    answer = read_answer(
                        body,
                        view,
                        records if enabled else catalogue(app, row.data, s),
                        summary,
                        data,
                        row.data.get("workbench", {}),
                        pilot_status=pilot_status,
                        memory=memory if enabled else None,
                        turn=turn,
                        contacts=contacts,
                        execution=dict(
                            owner=owner,
                            cancelled=event,
                            options=getattr(app.state, "assistant_options", tools.Options()),
                            mail=lambda reply: tools.replies(s, row.data, reply),
                            contacts=contacts,
                        ),
                    )
                    if event.is_set():
                        raise HTTPException(409, "turn_cancelled")
                    if enabled:
                        if "automation" not in answer:
                            dialogue.finish(memory, answer)
                        data.setdefault("dialogues", {})[body.thread] = memory.model_dump(
                            mode="json"
                        )
                    data["chat"] = [
                        *data.get("chat", []),
                        dict(
                            id=turn, question=body.text, answer=answer, conversation_id=body.thread
                        ),
                    ][-60:]
                ids = {t.get("conversation_id", "legacy") for t in data["chat"]}
                if "dialogues" in data:
                    data["dialogues"] = {k: v for k, v in data["dialogues"].items() if k in ids}
                if body.operation:
                    data["turn_receipts"] = [
                        *receipts,
                        dict(operation=body.operation, digest=digest, result=result),
                    ][-120:]
                data["aurora_titles"] = {
                    k: v for k, v in data.get("aurora_titles", {}).items() if k in ids
                }

            result = {"version": row.version + 1, "external_action": False}
            if body.operation:
                result["id"] = turn
            Workspace.change_in(s, update)
            return result


def read_answer(
    body,
    view,
    catalog,
    overview,
    assistant,
    local=None,
    *,
    pilot_status=None,
    memory=None,
    turn=None,
    execution=None,
    contacts=None,
):
    q = body.text.strip()
    if not q:
        raise HTTPException(422, "empty_question")
    now = datetime.now(UTC)
    answer = dict(
        checked_at=now.isoformat(),
        external_action=False,
        mode="aurora_local",
        application_automation="parked",
        conversation_id=body.thread,
        context_id=None,
        aurora_context=None,
    )

    def reply(text, kind="Information", rows=None, source="Local workspace"):
        if pilot_status:
            text += f" FreeHire search {pilot_status}. Any results are a sample."
            text += " Verify leads with the employer."
            source = "Local workspace · FreeHire"
        elif (kind == "Recommendation" or job) and (
            any(j.get("aggregator") for j in catalog)
            if memory is None
            else any(s["lead"] for s in answer.get("sources", []))
        ):
            text += " FreeHire results are a search sample. Verify each lead with the employer."
            source = "Local listings · FreeHire sample"
        return {
            **answer,
            "text": text,
            "aurora_kind": kind,
            "aurora_source": source,
            "aurora_rows": rows or [],
        }

    context = body.context
    job = None
    case = None
    turns = conversation.history(assistant, body.thread)
    prior = turns[-1].get("answer", {}).get("automation", {}).get("rule") if turns else None
    if body.automation and (not recipe.enabled() or memory is None):
        raise HTTPException(404)
    if memory is not None and recipe.enabled() and (body.automation or recipe.recognize(q, prior)):
        proposal = recipe.propose(q, prior, body.automation)
        if proposal["rule"]:
            answer.update(automation=proposal, handoff="automations")
        return reply(
            ("Inactive proposal · " + proposal["summary"] + ". " if proposal["rule"] else "")
            + proposal["question"],
            "Review" if proposal["rule"] else "Clarification",
        )
    if context:
        if context.kind == "role":
            if memory is not None:
                hint = (
                    memory.selected.hint
                    if memory.selected and memory.selected.key == context.key
                    else -1
                )
                job = catalog.locate(context.key, hint)[0]
            else:
                job = next((j for j in catalog if legacy_key(j) == context.key), None)
            if not job:
                raise HTTPException(409, "role_unavailable")
            label = job["title"] + " · " + job["company"]
            answer["context_id"] = job["application_url"]
        elif context.kind == "application":
            case = next((a for a in overview["applications"] if a["id"] == context.key), None)
            if not case:
                raise HTTPException(409, "case_unavailable")
            label = case["title"] + " · " + case["company"]
        else:
            if not view or str(view.revision) != context.key:
                raise HTTPException(409, "profile_changed")
            label = f"Profile revision {view.revision}"
        answer["aurora_context"] = {**context.model_dump(), "label": label}
    if memory is not None:
        q = dialogue.bare_question(q)
    route = intents.intent(q)["kind"]
    lower = q.casefold()
    readiness = memory is not None and re.fullmatch(
        r"(?:what(?:'|’)?s|what is) (?:still )?missing before i can apply[?. ]*|"
        r"(?:am i )?ready to apply[?. ]*",
        lower,
    )
    if (
        route == "send"
        or not readiness
        and re.search(r"\b(send|apply|submit|approve|execute|activate|schedule|retry)\b", lower)
    ):
        return reply(
            "No external action was taken. Use the original review workflow. "
            "STOP, exact approval, contact verification and budget checks still apply. "
            "Uncertain outcomes require manual reconciliation.",
            "Blocked",
        )
    from app.workbench.planner import resolve, tool_reply

    if overview.get("outcomes") and re.search("analytics|this month|response rate", lower):
        from app.workbench import reporting

        answer["handoff"] = "calendar"
        data = overview["outcomes"]
        rows = [
            [v["company"], v["kind"], v["at"]]
            for v in data["rows"]
            if v["kind"] in ("human", "interviews", "submissions")
        ]
        return reply(
            reporting.answer(data), "Information", rows=rows[:20], source="Local analytics"
        )
    if (
        memory is not None
        and overview.get("agenda", {}).get("preparation")
        and re.search(r"\b(prepar\w*|practi[cs]e)\b.*\binterview\b|\binterview prep", lower)
    ):
        if re.search(r"live (exam|assessment)|answer for me|take my", lower):
            return reply("I can offer private practice only.")
        answer.update(handoff="calendar")
        if not job and memory.selected:
            answer["aurora_context"] = dict(
                kind="role", key=memory.selected.key, label="Selected role"
            )
        return reply(
            "Open Calendar to prepare. Check the round and associated CV first.",
            "Review",
        )
    if memory is not None and execution:
        runner = tools.Execution(
            q=q,
            context=context,
            job=job,
            records=catalog,
            view=view,
            memory=memory,
            now=now,
            turn=turn,
            overview=overview,
            local=local or {},
            answer=answer,
            reply=reply,
            history=conversation.history(assistant, body.thread),
            workspace=lambda tool: workspace_read(
                tool, job, catalog, overview, case, context, view, reply, lower
            ),
            **execution,
        )
        return planner.orchestrate(q, execution["options"].graph, execution=runner)

    if not case:
        response = tool_reply(q, local or {}, job, answer, reply)
        if response:
            return response

    if memory is not None and not case:
        request = dialogue.parse(q, memory)
        response = dialogue.respond(
            request,
            memory,
            catalog,
            job,
            view,
            now,
            turn,
            answer,
            reply,
            overview,
            contacts=contacts,
        )
        if response:
            return response
    if not case and memory is None:
        response, job = resolve(
            q,
            catalog,
            view,
            now,
            conversation.history(assistant, body.thread),
            answer,
            reply,
            job,
            contacts=contacts,
        )
        if response:
            return response
    if "draft" in lower or "enquiry" in lower:
        return enquiry_preview(job, overview, reply)
    response = workspace_read(None, job, catalog, overview, case, context, view, reply, lower)
    if response:
        return response
    return legacy_read(route, job, view, catalog, now, overview, assistant, lower, q, reply)


def workspace_read(tool, job, catalog, overview, case, context, view, reply, lower):
    if tool == "saved" or tool is None and "saved" in lower:
        saved = set(overview["saved"])
        return reply(
            f"{len(saved)} saved opportunities.",
            rows=[[j["company"], j["title"]] for j in catalog if legacy_key(j) in saved][:10],
        )
    if (
        tool == "events"
        or tool is None
        and any(word in lower for word in ("interview", "deadline", "assessment", "calendar"))
    ):
        kinds = [k for k in ("interview", "deadline", "assessment") if k in lower]
        pending = [e for e in overview["events"] if not kinds or e["kind"] in kinds]
        return reply(
            f"{len(pending)} recorded events from today · " + overview["timezone"],
            rows=[
                [
                    e["title"],
                    e["kind"],
                    e.get("local")
                    or datetime.fromisoformat(e["at"])
                    .astimezone(ZoneInfo(overview["timezone"]))
                    .strftime("%d %b %Y %H:%M"),
                ]
                for e in pending[:20]
            ],
        )
    if tool == "applications" or tool is None and (case or "application" in lower):
        records = [case] if case else overview["applications"]
        held = any(a["status"] == "needs_verification" for a in records)
        return reply(
            "Manual reconciliation required. Do not retry."
            if held
            else f"{len(records)} assisted records.",
            "Uncertain" if held else "Information",
            [[a["title"], a["company"], a["status"]] for a in records[:20]],
        )
    if (
        tool == "profile"
        or tool is None
        and ("profile" in lower or (context and context.kind == "profile"))
    ):
        if not view:
            return reply("No connected profile.")
        return reply(
            f"Revision {view.revision} · {view.completeness.percent}% complete · "
            f"{view.completeness.pending} proposals pending.",
            rows=[
                ["Confirmed skill", f.value]
                for f in view.facts
                if f.kind == "skill" and active(f) and f.source != "demo"
            ][:20],
        )
    return None


def legacy_read(route, job, view, catalog, now, overview, assistant, lower, q, reply):
    if (route == "opportunities" and not job) or "find" in lower or "search" in lower:
        result = intents.opportunity_answer(
            list(catalog), q, now=now, track=overview.get("track") or "summer_2027"
        )
        rows = [
            [j.get("title"), j.get("company"), j.get("location")]
            for j in result.get("opportunities", [])[:10]
        ]
        return reply(
            "Catalogue results · check current availability in Discover."
            if rows
            else "No matching opportunities.",
            "Recommendation",
            rows,
        )
    if job:
        projected = project_catalog([job])[0]
        matching = matching_for(projected, overview["track"]) or {}
        policy = matching.get("application_policy", {})
        eligibility = policy.get("eligibility") or projected.get("eligibility") or "unknown"
        base = (
            assistant.get("documents", {}).get(assistant.get("base_id"), {})
            if overview["activeResume"]
            else {}
        )
        facts = (
            " ".join(
                f.value
                for f in view.facts
                if active(f) and f.source != "demo" and f.kind == "skill"
            )
            if view
            else ""
        )
        report = retrieval.explain_jd(job.get("description") or "", base.get("text") or facts)
        return reply(
            conversation.fit_text(report),
            rows=[
                ["Eligibility", eligibility],
                ["Recorded score", matching.get("alignment_score")],
                ["Requirements", policy.get("explanation")],
            ],
            source=job.get("source") or "Local listing",
        )
    return reply(
        "Live AI is disabled. Ask about saved opportunities, interviews, "
        "applications or your profile, or select a listing to compare evidence.",
        "Provider unavailable",
    )


def enquiry_preview(job, overview, reply, *, start_date=False):
    from app.opportunities.search import draft_route_blocked

    if job and job.get("aggregator"):
        return reply("Verify the original employer and application route first.", "Blocked")
    if job and (draft_route_blocked(job) or job.get("stale")):
        return reply("Verify this opportunity through its official portal.", "Blocked")
    if not job:
        return reply("Select an opportunity to preview an enquiry.")
    if job.get("closed") or job.get("link_status") in {"removed", "closed"}:
        return reply("This listing is closed. Check current source information.", "Blocked")
    draft = dict(
        company=job["company"],
        recipient=None,
        subject="Enquiry about " + job["title"],
        body=f"Hello,\n\nCould you confirm whether the {job['title']} "
        f"position at {job['company']} is still accepting applications? "
        "I would appreciate details about the requirements and next steps."
        "\n\nThank you.",
        resume=overview["activeResume"],
    )
    if start_date:
        draft["body"] = (
            f"Hello,\n\nCould you confirm the start date for {job['title']} at {job['company']} "
            "and whether enquiries are welcome?\n\nThank you."
        )
    return {
        **reply(
            "Unsent enquiry · Verify the recipient and review the exact content "
            "before any approval.",
            "Draft",
        ),
        "aurora_draft": draft,
    }
