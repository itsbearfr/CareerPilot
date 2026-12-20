"""Offline, version 2. Historical inputs are read only."""

import argparse
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from app.intelligence.semantic import LocalEmbeddings
from app.workbench.ranking import bm25, tokens

ROOT = Path(__file__).resolve().parents[3]


def validate(cases):
    groups = {}
    for case in cases:
        if case["split"] not in {"development", "held_out", "held-out", "test"}:
            raise ValueError("split")
        for job in case["jobs"]:
            key = job.get("group") or " ".join(tokens(job["text"]))
            if groups.setdefault(key, case["split"]) != case["split"]:
                raise ValueError("split_leak")
            if job["relevance"] not in range(4) or type(job["eligible"]) is not bool:
                raise ValueError("label")


def metrics(jobs, scores):
    if len(scores) != len(jobs) or not all(math.isfinite(v) for v in scores):
        raise ValueError("scores")
    ids = sorted((i for i, j in enumerate(jobs) if j["eligible"]), key=lambda i: -scores[i])
    labels = [jobs[i]["relevance"] for i in ids]

    def dcg(seq):
        return sum((2**v - 1) / math.log2(i + 2) for i, v in enumerate(seq))

    def hits(seq):
        return sum(v >= 2 for v in seq)

    result = {
        f"ndcg@{n}": dcg(labels[:n]) / max(1e-9, dcg(sorted(labels, reverse=True)[:n]))
        for n in [3, 10]
    }
    for n in [2, 10]:
        result[f"precision@{n}"] = hits(labels[:n]) / max(1, len(labels[:n]))
    if hits(labels):
        result["recall@10"] = hits(labels[:10]) / hits(labels)
    result["hard_conflicts"] = sum(not jobs[i]["eligible"] for i in ids)
    result["false_exclusions"] = sum(
        i not in ids and j["eligible"] and j["relevance"] >= 2 for i, j in enumerate(jobs)
    )
    result["unique_text_fraction"] = len({jobs[i]["text"] for i in ids[:10]}) / max(
        1, len(ids[:10])
    )
    return result


def compare(cases, model=None):
    validate(cases)
    rows = defaultdict(list)
    for c in cases:
        docs = [j["text"] for j in c["jobs"]]
        q = c["profile"]
        terms = set(tokens(q))
        for name in ["keyword", "bm25"] + (["minilm", "hybrid"] if model else []):
            started = time.perf_counter()
            if name == "keyword":
                base = [len(terms & set(tokens(d))) / max(1, len(terms)) for d in docs]
                scores = base
            elif name == "bm25":
                scores = bm25(docs, q)
            else:
                scores = model.compare(q, docs)
                if name == "hybrid":
                    scores = [0.8 * a + 0.2 * b for a, b in zip(base, scores, strict=True)]
            elapsed = 1000 * (time.perf_counter() - started)
            rows[c["split"] + "/" + name].append(dict(ms=elapsed, **metrics(c["jobs"], scores)))
    summary = {}
    for key, items in rows.items():
        times = sorted(r["ms"] for r in items)
        aggregate = {
            m: round(mean(i[m] for i in items if m in i), 4)
            for m in set().union(*items)
            if m != "ms"
        }
        summary[key] = dict(
            queries=len(items),
            p50_ms=round(median(times), 4),
            p95_ms=round(times[math.ceil(len(times) * 0.95) - 1], 4),
            provider_calls=0,
            **aggregate,
        )
    return summary


def offline_weight(events):
    """Opt-in temporal experiment. Only fit a mixing weight from explicit labels."""
    if len(events) < 100:
        return None
    rows = sorted(events, key=lambda e: e["at"])
    cutoff = int(len(rows) * 0.8)
    train, test = rows[:cutoff], rows[cutoff:]
    if train[-1]["at"] >= test[0]["at"] or len({r["label"] for r in train}) < 2:
        return None

    def error(rows, w):
        return mean((w * e["keyword"] + (1 - w) * e["bm25"] - e["label"]) ** 2 for e in rows)

    w = min([0, 0.25, 0.5, 0.75, 1], key=lambda w: error(train, w))
    return dict(weight=w, held_out_error=error(test, w), baseline=error(test, 1))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reviewed", type=Path)
    parser.add_argument("--embeddings", action="store_true")
    args = parser.parse_args()
    cases = json.loads(
        (args.reviewed or ROOT / "evaluation/intelligence_cases.json").read_text("utf8")
    )["cases"]
    if args.reviewed and not all(
        c.get("reviewed") and all(j.get("group") for j in c["jobs"]) for c in cases
    ):
        raise ValueError("review_and_groups_required")
    model = LocalEmbeddings() if args.embeddings else None
    print(
        json.dumps(
            dict(
                version=2,
                source="reviewed" if args.reviewed else "synthetic",
                pairs=sum(len(c["jobs"]) for c in cases),
                results=compare(cases, model),
                reranker="unavailable",
            ),
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
