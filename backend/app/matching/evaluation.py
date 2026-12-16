"""Small synthetic regression evaluation; not a real-world quality benchmark."""

import copy
import json
from pathlib import Path

from app.matching.engine import match
from app.matching.schemas import MatchRequest


def merge(base, overrides):
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def load_cases(path: Path):
    data = json.loads(path.read_text("utf-8"))
    for case in data["cases"]:
        payload = merge(copy.deepcopy(data["base_request"]), case["overrides"])
        yield case, MatchRequest.model_validate(payload)


def evaluate(path: Path):
    rows = []
    for case, request in load_cases(path):
        result = match(request)
        rows.append(
            {
                "id": case["id"],
                "expected": case["expected"],
                "actual": result.eligibility,
                "score": result.score,
            }
        )
    labels = ("eligible", "ineligible", "uncertain")
    confusion = {expected: {actual: 0 for actual in labels} for expected in labels}
    for row in rows:
        confusion[row["expected"]][row["actual"]] += 1
    tp = confusion["eligible"]["eligible"]
    predicted = sum(confusion[label]["eligible"] for label in labels)
    positives = sum(confusion["eligible"].values())
    return {
        "dataset": path.name,
        "kind": "synthetic deterministic regression; no live LLM calls",
        "cases": len(rows),
        "accuracy": sum(r["actual"] == r["expected"] for r in rows) / len(rows),
        "eligible_precision": tp / predicted if predicted else None,
        "eligible_recall": tp / positives if positives else None,
        "confusion_matrix": confusion,
        "results": rows,
    }
