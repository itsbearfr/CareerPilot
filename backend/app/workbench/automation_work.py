"""R9 safe discovery lane. Selection and every effect have separate commit fences."""

from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta

from app.repositories.planning import state
from app.workbench import automations as rules
from app.workbench import job_queue as queue
from app.workbench import job_work, occurrences, worker
from app.workbench.automations import now_for, require
from app.workbench.common import clock
from app.workbench.planner import fingerprint
from app.workbench.projection import select_items


def fence(app, s, run, key, attempt, finish=False):
    with queue.locked(s, app) as index:
        task = queue.get(index, key)
        require(
            task["resource"] == occurrences.PREFIX + run["id"]
            and task["status"] == "working"
            and task["attempts"] == attempt
            and not queue.expired(task, clock()),
            "claim_lost",
        )
        if finish:
            summary = dict(
                selected=len(run["selection"]),
                prepared=len(run["items"]),
                held=run["info"]["counts"]["held"] + len(run["holds"]),
            )
            task["summary"] = summary
            require(worker.finish(task, attempt, "ok", clock()))
            queue.forget(s, key)
        else:
            task["progress"] = 40 + int(50 * len(run["items"]) / max(1, len(run["selection"])))
        occurrences.verify(app, s)


def finish_run(run, plan, data):
    if "digest" in plan.steps:
        counts = Counter(job_work.events(data.get("workbench", {})).values())
        run["digest"] = dict(
            id=fingerprint([run["id"], "digest"]),
            events=dict(counts),
            shortlist=[v["key"] for v in run["selection"]],
        )
        run["steps"]["digest"] = "done"
    held = run["holds"] or run["info"]["counts"]["held"]
    run["status"] = (
        ("partial" if held else "done") if run["selection"] else "held" if held else "empty"
    )


def advance(app, key, attempt, rid):
    with app.state.sessions.begin() as s:
        row = state(s)
        book = rules.read(s)
        record = occurrences.fetch(s, rid)
        run = deepcopy(record.data)
        event = occurrences.Event(uid=run["uid"], revision=run["revision"], at=run["at"])
        saved, plan = occurrences.current(app, s, book, event, run["mode"] == "manual")
        require(
            run["job"] == key
            and saved["version"] == run["version"]
            and book["runs"][rid] == key
            and now_for(app) - datetime.fromisoformat(run["accepted"]) < timedelta(hours=1)
        )
        now = now_for(app)
        complete = False
        if "selection" not in run:
            info, selected, stamp = select_items(app, s, row, plan, now)
            run.update(
                info=info,
                selection=selected,
                inputs=stamp,
                started=now.isoformat(),
                status="working",
            )
            run["steps"]["find"] = "done"
        else:
            finish_run(run, plan, row.data)
            run["completed"] = now.isoformat()
            complete = True
        fence(app, s, run, key, attempt, complete)
        record.data = run
        record.version += 1
        return complete


def execute(app, key, attempt, rid):
    for _ in range(22):  # select, at most twenty review items, finish
        if advance(app, key, attempt, rid):
            return
    raise ValueError("step_limit")
