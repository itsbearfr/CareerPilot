"""Authenticated matching over deterministic disposable member catalogues."""

import argparse
import json
import os
import statistics
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from functools import wraps
from threading import Barrier
from unittest.mock import patch

from benchmark_ingestion import database, initialize, measured
from board_smoke import API, client, provision, read
from matching_smoke import QUESTION, application


def run(private, n, method):
    from app.dashboard import aurora_data
    from app.workbench import ranking
    from app.workbench.samples import listing, seed

    jobs = [
        listing(
            i,
            title="AI Internship" if i % 5 == 0 else "Backend Internship",
            description=f"Python FastAPI SQL synthetic project {i}",
        )
        for i in range(n)
    ]
    rows = []
    components = defaultdict(list)

    def instrument(stack, module, key):
        original = getattr(module, key)

        @wraps(original)
        def run(*a, **kw):
            stamp = time.perf_counter()
            result = original(*a, **kw)
            components[key].append(round(1000 * (time.perf_counter() - stamp), 3))
            return result

        stack.enter_context(patch.object(module, key, run))

    with ExitStack() as stack:
        target = stack.enter_context(database(private, 45477, "speed"))
        engine = target[0]
        provision(engine)
        host, tokens = application(stack, [target], jobs)
        readers = [stack.enter_context(client(host, tokens[0])) for _ in range(4)]
        primary = readers[0]
        version = seed(primary)["version"]
        state = read(primary)
        body = dict(version=state["version"], profileVersion=version)
        request = primary.post(
            API + "/ranking/interpret", json=dict(version=body["version"], text=QUESTION)
        )
        request.raise_for_status()
        spec = request.json()
        spec["retrieval"] = method
        for module, key in [
            (ranking, "rank"),
            (ranking, "retrieve"),
            (aurora_data, "project_catalog"),
            (aurora_data, "query_projected"),
        ]:
            instrument(stack, module, key)
        encoder = None
        if method not in ("keyword", "bm25"):
            ranking.model.cache_clear()
            start = time.perf_counter()
            encoder = ranking.model()
            print(
                "Local model initialization ms",
                round((time.perf_counter() - start) * 1000, 3),
                flush=True,
            )

        def snapshot():
            return [encoder.hits, encoder.misses, len(encoder.cache)] if encoder else None

        def search(c, *, remember=False, browse=False):
            path = "/search" if browse else "/ranking"
            params = (
                dict(body, text=QUESTION)
                if browse
                else dict(body, details=True, spec=spec, remember=remember)
            )
            started = time.perf_counter()
            res = c.post(API + path, json=params)
            res.raise_for_status()
            data = res.json()
            elapsed = 1000 * (time.perf_counter() - started)
            if not browse:
                assert data["info"]["method"] == method
                assert data["info"]["totals"] == dict(matches=n, review=0, excluded=0)
                ids = [v["key"] for v in data["groups"]["matches"]]
            else:
                assert data["total"] == 10
                ids = [v["id"] for v in data["items"]]
            return round(elapsed, 3), ids

        def record(label, count=1, **kw):
            barrier = Barrier(count)

            def one(c):
                barrier.wait(timeout=30)
                return search(c, **kw)

            def batch():
                if count == 1:
                    return [one(primary)]
                with ThreadPoolExecutor(max_workers=count) as pool:
                    return list(pool.map(one, readers))

            components.clear()
            initial = snapshot()
            cpu = time.process_time()
            outputs, metrics = measured(engine, batch)
            cpu_ms = round(1000 * (time.process_time() - cpu), 3)
            assert all(row[1] == outputs[0][1] for row in outputs)
            latencies = [t for t, _ in outputs]
            datum = dict(
                n=n,
                method=method,
                label=label,
                latencies=latencies,
                elapsed=metrics["seconds"],
                calls=metrics["calls"],
                cpu_ms=cpu_ms,
                rss=metrics["peak"],
                components=dict(components),
                before=initial,
                after=snapshot(),
            )
            rows.append(datum)
            print(
                n,
                method,
                label,
                round(statistics.median(latencies), 1),
                metrics["seconds"],
                metrics["calls"],
                flush=True,
            )
            return outputs[0][1]

        ids = record("cold", remember=True)
        body["version"] = read(primary)["version"]
        for _ in range(3):
            assert record("warm", remember=True) == ids
        assert record("read_only") == ids
        assert record("four", 4) == ids
        if method == "keyword":
            shown = record("discover", browse=True)
            assert shown == ids[: len(shown)] and shown
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", action="store_true")
    parser.add_argument(
        "--sizes", nargs="+", type=int, choices=(500, 5000, 10000), default=[500, 5000, 10000]
    )
    args = parser.parse_args()
    private = initialize()
    if args.models:
        os.environ["CAREERPILOT_LOCAL_MINILM"] = "1"
    from app.workbench.ranking import available

    methods = available()[2:] if args.models else available()[:2]
    if not methods:
        raise SystemExit("Approved local assets unavailable")
    dest = private / "v2-r5"
    dest.mkdir(exist_ok=True)
    if dest.is_symlink() or dest.resolve().parent != private:
        raise ValueError("private_output")
    for size in args.sizes:
        for name in methods:
            rows = run(private, size, name)
            (dest / f"latency-{size}-{name}.json").write_text(json.dumps(rows, indent=2), "utf8")


if __name__ == "__main__":
    main()
