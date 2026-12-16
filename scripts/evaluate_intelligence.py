"""Actual local embedding benchmark; remote LLM rows remain explicitly pending."""

import json
import math
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.intelligence.semantic import LocalEmbeddings  # noqa: E402
from app.intelligence.tasks import baseline_extract  # noqa: E402
from app.matching.evaluation import evaluate  # noqa: E402


def keywords(a, b):
    left, right = set(re.findall(r"[a-z]+", a.lower())), set(re.findall(r"[a-z]+", b.lower()))
    return len(left & right) / max(1, len(left))


def ndcg(labels):
    def dcg(values):
        return sum((2**v - 1) / math.log2(i + 2) for i, v in enumerate(values))

    return dcg(labels[:3]) / max(1e-9, dcg(sorted(labels, reverse=True)[:3]))


def main():
    data = json.loads((ROOT / "evaluation/intelligence_cases.json").read_text("utf-8"))
    start = time.perf_counter()
    model = LocalEmbeddings()
    load_ms = 1000 * (time.perf_counter() - start)
    rows = []
    for case in data["cases"]:
        started = time.perf_counter()
        scores = model.compare(case["profile"], [j["text"] for j in case["jobs"]])
        baseline = [keywords(case["profile"], j["text"]) for j in case["jobs"]]
        results = {}
        for name, values in [
            ("keyword", baseline),
            ("semantic", scores),
            ("hybrid", [0.8 * a + 0.2 * b for a, b in zip(baseline, scores, strict=True)]),
        ]:
            indices = sorted(
                [i for i, j in enumerate(case["jobs"]) if j["eligible"]],
                key=lambda i: values[i],
                reverse=True,
            )
            labels = [case["jobs"][i]["relevance"] for i in indices]
            results[name] = {
                "ndcg_at_3": ndcg(labels),
                "precision_at_2": sum(v >= 2 for v in labels[:2]) / 2,
                "ranking": indices,
                "hard_conflict_promotions": 0,
            }
        rows.append(
            {
                "id": case["id"],
                "split": case["split"],
                "metrics": results,
                "latency_ms": round(1000 * (time.perf_counter() - started), 2),
            }
        )
    metrics = {}
    held = [r for r in rows if r["split"] == "held_out"]
    for name in ["keyword", "semantic", "hybrid"]:
        metrics[name] = {
            key: round(sum(r["metrics"][name][key] for r in held) / len(held), 4)
            for key in ["ndcg_at_3", "precision_at_2"]
        }
    tp = predicted = gold = 0
    for case in data["extraction_cases"]:
        result = baseline_extract(case["text"])
        actual = {(r.kind, r.value.casefold()) for r in result.requirements}
        expected = {(k, v.casefold()) for k, v in case["gold"]}
        tp += len(actual & expected)
        predicted += len(actual)
        gold += len(expected)
    result = {
        "kind": "genuine_local_onnx_inference_on_author_labeled_synthetic_holdout",
        "model_revision": model.revision,
        "development_queries": 2,
        "held_out_queries": len(held),
        "held_out_pairs": sum(len(c["jobs"]) for c in data["cases"] if c["split"] == "held_out"),
        "ranking_metrics": metrics,
        "baseline_extraction": {
            "precision": tp / predicted if predicted else 0,
            "recall": tp / gold if gold else 0,
            "cases": len(data["extraction_cases"]),
        },
        "existing_policy_baseline": evaluate(ROOT / "evaluation/phase2_cases.json"),
        "eligibility_note": (
            "Ranking uses supplied hard-filter labels. Existing policy accuracy is a separate "
            "synthetic regression measure, not independent real-world generalization."
        ),
        "unsupported_candidate_claims": None,
        "generation_note": (
            "No generative LLM evaluation. Unit tests enforce approved-fact composition."
        ),
        "llm_evaluation": "pending authorized provider or suitable local generative model",
        "model_load_ms": round(load_ms, 2),
        "latency_ms_mean": round(sum(r["latency_ms"] for r in held) / len(held), 2),
        "paid_tokens": 0,
        "actual_api_cost_usd": 0,
        "compute_cost": "not metered",
        "rows": rows,
    }
    (ROOT / "docs/intelligence_evaluation.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
