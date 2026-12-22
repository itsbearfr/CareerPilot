"""Offline independent positive and negative controls, with no inference."""

import sys
from pathlib import Path


def evaluate():
    from app.workbench.studio import build
    from app.workbench.tailoring import Choice, candidates, compose, coverage, defaults, variants
    from fastapi import HTTPException
    from studio_cases import inputs, roles

    results = []
    for reverse, linked in [(False, False), (False, True), (True, False), (True, True)]:
        facts, notes = inputs(reverse, linked)
        for index, (job, preset) in enumerate(zip(roles(), ["ai", "backend"], strict=True)):
            expected = [["Page cloud", "Query console"], ["Cascade", "Orchid"]][int(reverse)][index]
            old = next(r for r in build(job, facts, preset) if r["kind"] == "project")
            rows = candidates(job, facts, notes, preset)
            selected = next(r for r in rows if r["project"])
            assert selected["project"].split(" · ")[0] == expected
            options = [
                c if c.action == "omit" else Choice(id=c.id, action="accept")
                for c in defaults(rows)
            ]
            blocks = compose(rows, options)
            source = next(f for f in facts if f.value == expected)
            assert source.id == selected["fact"]
            assert selected["field"] == "contribution"
            text = "\n".join(b["text"] for b in blocks)
            assert (
                "Implemented PDF text extraction and evaluated "
                "the team’s NLP summarizer on 100 held-out documents." in text
            )
            assert "Implemented FastAPI endpoints and PostgreSQL indexes." in text
            assert "120 ms to 80 ms in a local benchmark on 10,000 synthetic records" in text
            assert ("As a result" in text) == linked
            assert "Redis" not in text
            assert (
                next(r for r in coverage(job, rows, options) if r["term"] == "Redis")["status"]
                == "missing"
            )
            actions = [r for r in rows if r["field"] == "contribution"]
            nlp = next(r for r in actions if "NLP" in r["original"])
            backend = next(r for r in actions if "FastAPI" in r["original"])

            def try_edit(row, edit, rows=rows, options=options):
                copy = options.copy()
                copy[rows.index(row)] = Choice(id=row["id"], action="edit", text=edit)
                try:
                    compose(rows, copy)
                except HTTPException as e:
                    assert e.status_code == 422
                    return False
                return True

            for bad in [
                *INVALID,
                backend["suggestion"],
                "Median query time changed from 120 ms to 80 ms",
            ]:
                assert not try_edit(nlp, bad)
            for bad in [*INVALID, nlp["suggestion"]]:
                assert not try_edit(backend, bad)
            for row in [nlp, backend]:
                assert try_edit(row, row["suggestion"]) and try_edit(row, row["options"][-1])
            results.append(
                dict(
                    preset=preset,
                    reversed=reverse,
                    linked=linked,
                    manualFirst=old["original"],
                    manualCorrect=old["original"] == expected,
                    first=expected,
                    attribution="1/1",
                    rewrite="2/2",
                    unsupported="0/15",
                    validBlocked="0/4",
                    missing="1/1",
                )
            )
    assert variants("I did not deploy the prototype") == ["I did not deploy the prototype"]
    return results


# Keep expected facts out of fixture inputs.
INVALID = [
    "Trained a language model on 100 documents",
    "Achieved 100% accuracy",
    "I built the entire NLP summarizer alone",
    "Served 10,000 users",
    "Cut production p95 by 40%",
    "Added Redis to the API",
]

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    for row in evaluate():
        print(row)
