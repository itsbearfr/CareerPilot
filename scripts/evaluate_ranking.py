"""Offline R5 measurements. Never writes the Intelligence benchmark or loads remote models."""

import argparse
import copy
import json
import math
import os
import statistics
import time
from contextlib import ExitStack
from types import SimpleNamespace

from benchmark_ingestion import ROOT, database, initialize
from board_smoke import API, client, provision, read
from matching_smoke import NOW, QUESTION, application

METHODS = ("keyword", "bm25", "minilm", "hybrid", "rrf")


def original():
    from evaluate_intelligence import keywords

    data = json.loads((ROOT / "evaluation/intelligence_cases.json").read_text("utf8"))
    archive = json.loads((ROOT / "docs/intelligence_evaluation.json").read_text("utf8"))
    held = [c for c in data["cases"] if c["split"] == "held_out"]
    assert len(held) == 6 and sum(len(q["jobs"]) for q in held) == 30
    verified = {}
    for name, metrics in archive["ranking_metrics"].items():
        vals = []
        for case in held:
            jobs = case["jobs"]
            reported = next(r for r in archive["rows"] if r["id"] == case["id"])["metrics"][name]
            ids = reported["ranking"]
            pool = [i for i, item in enumerate(jobs) if item["eligible"]]
            assert sorted(ids) == pool
            if name == "keyword":
                assert ids == sorted(
                    pool, key=lambda i: keywords(case["profile"], jobs[i]["text"]), reverse=True
                )
            labels = [jobs[i]["relevance"] for i in ids]
            vals.append((ndcg(labels, labels, 3), sum(v >= 2 for v in labels[:2]) / 2))
        actual = [round(statistics.mean(v), 4) for v in zip(*vals, strict=True)]
        assert actual == [metrics["ndcg_at_3"], metrics["precision_at_2"]]
        verified[name] = actual
    return dict(archive_recomputed=verified, rerun=["keyword"], held_queries=6, held_pairs=30)


def ndcg(actual, all_values, k):
    def gain(seq):
        return sum((2**v - 1) / math.log2(i + 2) for i, v in enumerate(seq[:k]))

    ideal = gain(sorted(all_values, reverse=True))
    return gain(actual) / ideal if ideal else None


def metrics(ids, judgments, retrieved):
    assert set(ids) == set(retrieved) == set(judgments) and len(set(ids)) == len(ids) == len(
        retrieved
    )
    grade = [judgments[i] for i in ids]
    count = sum(v >= 2 for v in grade)

    def recall(order):
        return sum(judgments[i] >= 2 for i in order[:10]) / count if count else None

    def precision(k):
        return sum(x >= 2 for x in grade[:k]) / k if len(ids) >= k else None

    return dict(
        ndcg3=ndcg(grade, grade, 3),
        p2=precision(2),
        ndcg10=ndcg(grade, grade, 10),
        p10=precision(10),
        recall10=recall(ids),
        retrieval10=recall(retrieved),
    )


def ranking(split):
    from app.opportunities.identity import identify
    from app.workbench.ranking import Spec, available, rank
    from app.workbench.samples import listing

    data = json.loads((ROOT / "evaluation/r5_cases.json").read_text("utf8"))
    assert data["version"] == "r5.1"
    queries = data["queries"]
    for name in data["pools"]:
        assert len({q["split"] for q in queries if q["pool"] == name}) == 1
    report = []
    for case in queries:
        if case["split"] != split:
            continue
        jobs = [
            listing(r["id"], title=r["title"], required_skills=r["skills"], description="")
            for r in data["pools"][case["pool"]]
        ]
        keys = {identify(j).canonical_id: j["external_id"] for j in jobs}
        facts = [SimpleNamespace(kind="skill", value=s) for s in case["terms"]]
        for method in available():
            args = Spec(preferred=case["terms"], retrieval=method, limit=50)
            info = {}
            start = time.perf_counter()
            result = rank(jobs, args, facts, NOW, details=info)
            elapsed = 1000 * (time.perf_counter() - start)
            assert len(result["matches"]) == len(jobs)
            if info["method"] != method:
                report.append(dict(query=case["id"], method=method, fallback=info["fallback"]))
                continue
            final = result["matches"]
            raw = sorted(final, key=lambda v: (-v["weights"]["retrieval"], v["canonicalId"]))
            retrieval = [keys[r["canonicalId"]] for r in raw]
            for label, rows in [(method + "_only", raw), (method, final)]:
                ids = [keys[r["canonicalId"]] for r in rows]
                values = metrics(ids, case["judgments"], retrieval)
                report.append(
                    dict(
                        query=case["id"],
                        method=label,
                        ids=ids,
                        metrics=values,
                        rank_ms=elapsed if rows is final else None,
                    )
                )
    summary = {}
    for method in sorted({r["method"] for r in report if "metrics" in r}):
        rows = [r for r in report if r["method"] == method and "metrics" in r]
        summary[method] = {}
        for metric in rows[0]["metrics"]:
            values = [r["metrics"][metric] for r in rows if r["metrics"][metric] is not None]
            summary[method][metric] = round(statistics.mean(values), 5) if values else None
        times = [r["rank_ms"] for r in rows if r["rank_ms"] is not None]
        summary[method]["rank_ms"] = round(statistics.median(times), 3) if times else None
    return dict(split=split, summary=summary, queries=report)


# Independent expected groups and evidence. Only the service sees unlabelled listing dictionaries.
BLOCKED = {
    "low": "pay.below_minimum",
    "unpaid": "pay.unpaid",
    "US": "country",
    "onsite": "work_mode",
    "closed": "closed",
    "excluded": "employer.excluded",
    "R": "role",
    "conflict": "policy.Recorded ineligible",
}
UNCLEAR = {
    "unknown": "pay.unknown",
    "annual": "pay.incomparable",
    "currency": "pay.incomparable",
    "award": "pay.incomparable",
    "range": "pay.overlapping_range",
    "no-year": "graduate",
    "no-region": "country",
}
GOOD = {"monthly", "threshold", "official", "aggregator"}


def inspect(groups, names, policy):
    by_group = {k: {names[j["canonicalId"]] for j in v} for k, v in groups.items()}
    assert sum(len(v) for v in groups.values()) == len(names)
    observed = {names[j["canonicalId"]]: j["assessment"] for rows in groups.values() for j in rows}
    expected = {"excluded": set(BLOCKED), "matches": GOOD.copy(), "review": set()}
    expected[{"include": "matches", "review": "review", "exclude": "excluded"}[policy]].update(
        UNCLEAR
    )
    reasons = []
    for key, code in {**BLOCKED, **UNCLEAR, **dict.fromkeys(GOOD, "pay.paid")}.items():
        state = "missing" if key in UNCLEAR else "conflict" if key in BLOCKED else "pass"
        if key not in observed or (code, state) not in [
            (e["code"], e["state"]) for e in observed[key]["evidence"]
        ]:
            reasons.append(key)
    wrong = [k for k in UNCLEAR if k not in observed or observed[k]["eligibility"] != "uncertain"]
    return dict(
        hard_promotions=len(by_group["matches"] & BLOCKED.keys()),
        false_exclusions=len(expected["matches"] - by_group["matches"]),
        errors={k: sorted(v ^ by_group[k]) for k, v in expected.items() if v != by_group[k]},
        reasons=reasons,
        unknown_errors=wrong,
        groups={k: sorted(v) for k, v in by_group.items()},
    )


def end_to_end(private):
    from app.opportunities.identity import identify
    from app.workbench.samples import catalogue, seed

    jobs = catalogue()
    names = {identify(j).canonical_id: j["external_id"] for j in jobs}
    checks = []
    with ExitStack() as stack:
        target = stack.enter_context(database(private, 45474, "evaluation"))
        provision(target[0])
        host, tokens = application(stack, [target], jobs)
        c = stack.enter_context(client(host, tokens[0]))
        profile = seed(c)
        version = read(c)["version"]
        parsed = c.post(API + "/ranking/interpret", json=dict(version=version, text=QUESTION))
        parsed.raise_for_status()
        for method in METHODS:
            for mode in ("review", "include", "exclude"):
                args = dict(
                    parsed.json(), retrieval=method, unknowns=mode, unknown_pay=mode, limit=50
                )
                start = time.perf_counter()
                response = c.post(
                    API + "/ranking",
                    json=dict(
                        spec=args,
                        profileVersion=profile["version"],
                        version=version,
                        remember=False,
                        details=True,
                    ),
                )
                response.raise_for_status()
                body = response.json()
                elapsed = (time.perf_counter() - start) * 1000
                outcome = inspect(body["groups"], names, mode)
                checks.append(dict(policy=mode, ms=elapsed, info=body["info"], **outcome))
        groups = copy.deepcopy(body["groups"])
        i = next(i for i, r in enumerate(groups["excluded"]) if names[r["canonicalId"]] == "US")
        groups["matches"][0], groups["excluded"][i] = groups["excluded"][i], groups["matches"][0]
        control = inspect(groups, names, "exclude")
        assert control["hard_promotions"] == control["false_exclusions"] == 1
    return dict(checks=checks, negative_control=control)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--track", choices=["end-to-end", "development", "held_out", "original"], required=True
    )
    parser.add_argument("--models", action="store_true", help="Opt in to existing local files only")
    args = parser.parse_args()
    private = initialize()
    if args.models:
        os.environ["CAREERPILOT_LOCAL_MINILM"] = "1"
    from app.workbench.ranking import available
    from benchmark_ingestion import evidence_root

    destination = evidence_root(private, "v2-r5")
    destination.mkdir(exist_ok=True)
    if destination.is_symlink() or destination.resolve().parent != private:
        raise ValueError("private_output")
    if args.track == "end-to-end":
        result = end_to_end(private)
    elif args.track == "original":
        result = original()
    else:
        result = ranking(args.track)
    result["available"] = available()
    name = args.track + ("-local" if args.models else "") + ".json"
    (destination / name).write_text(json.dumps(result, indent=2, allow_nan=False), "utf8")
    print(
        name,
        result.get("summary", result.get("archive_recomputed", len(result.get("checks", [])))),
        available(),
    )
    for check in result.get("checks", []):
        assert not any(
            check[k]
            for k in ("errors", "reasons", "hard_promotions", "false_exclusions", "unknown_errors")
        ), check
    if args.models and (
        "minilm" not in available()
        or any("fallback" in r for r in result.get("queries", []))
        or any("fallback" in r["info"] for r in result.get("checks", []))
    ):
        raise SystemExit("Model measurements unavailable. See the recorded method and fallback.")


if __name__ == "__main__":
    main()
