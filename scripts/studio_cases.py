"""Independent invented student inputs. No catalogue or model downloads."""

from app.workbench.library import Entry, Measurement, record
from app.workbench.samples import listing


def inputs(reverse=False, linked=False):
    measure = Measurement(
        statistic="Median query time",
        start="120",
        end="80",
        unit="ms",
        environment="a local benchmark",
        workload="10,000 synthetic records",
        linked=linked,
    )
    names = (
        ["Page cloud", "Query console", "Garden app"]
        if not reverse
        else ["Cascade", "Orchid", "FastAPI NLP Redis search engine"]
    )
    entries = [Entry(kind="skill", value=v) for v in ("Python", "SQL", "FastAPI")] + [
        Entry(
            kind="project",
            value=names[0],
            scope="Team project",
            contribution="I implemented PDF text extraction and "
            "evaluated the team’s NLP summarizer on 100 held-out documents",
            teamTools=["Redis"],
        ),
        Entry(
            kind="project",
            value=names[1],
            scope="Prototype",
            contribution="I implemented FastAPI endpoints and PostgreSQL indexes",
            metric=measure,
        ),
        Entry(
            kind="project",
            value=names[2],
            scope="Personal project",
            contribution="I planted flowers",
        ),
    ]
    facts = []
    notes = {}
    for entry in entries:
        item = record(entry, None)
        item.id = f"source-{len(facts)}"
        item.status = "confirmed"
        notes[item.id] = entry.model_dump(include={"scope", "dates", "metric", "teamTools"})
        facts.append(item)
    if reverse:
        facts.reverse()
    return facts, notes


def roles():
    return [
        listing(
            101,
            title="AI engineering internship",
            description="NLP • PDF processing and evaluation. Preferred: Python",
            required_skills=["NLP", "Python", "Redis"],
        ),
        listing(
            102,
            title="Backend engineering internship",
            description="Build FastAPI endpoints and PostgreSQL indexes. Preferred: SQL",
            required_skills=["FastAPI", "PostgreSQL", "Redis"],
        ),
    ]
