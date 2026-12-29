"""One local entry point. Child names and inputs come exclusively from the suite inventory."""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import runpy
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from xml.etree import ElementTree

import v2_baseline as baseline
from workbench_demo import ROOT, cluster

TASKS = {
    "smoke": "scripts/workbench_demo.py --smoke",
    "referrals": "scripts/workbench_demo.py --smoke --referrals",
    "workspace": "scripts/workspace_smoke.py",
    "r3ingest": "scripts/benchmark_ingestion.py {stamp} --runs 1 --sizes 500",
    "r3readers": "scripts/benchmark_ingestion_readers.py {stamp} --sizes 10000",
    "command_replay": "scripts/verify_rollback_commands.py",
    "upgrade_replay": "scripts/verify_upgrade_replay.py",
    "paging": "scripts/verify_paging.py",
    "view_recovery": "scripts/verify_view_recovery.py",
    "open_views": "scripts/verify_open_views.py",
    "board": "scripts/board_smoke.py",
    "matching": "scripts/matching_smoke.py",
    "rank-original": "scripts/evaluate_ranking.py --track original",
    "rank-development": "scripts/evaluate_ranking.py --track development",
    "rank-end-to-end": "scripts/evaluate_ranking.py --track end-to-end",
    "rank-held_out": "scripts/evaluate_ranking.py --track held_out",
    "conversation": "scripts/conversation_smoke.py",
    "assistant": "scripts/evaluate_assistant.py",
    "r7connected": "scripts/outreach_smoke.py",
    "r7bounds": "scripts/outreach_smoke.py --boundaries",
    "r7eval": "scripts/evaluate_outreach.py",
    "review_policy": "scripts/verify_policy_review.py",
    "review_fences": "scripts/verify_review_fences.py",
    "r8eval": "scripts/evaluate_studio.py",
    "r8restore": "scripts/verify_studio_restore.py",
    "r8verify": "scripts/verify_studio.py",
    "r8handoff": "scripts/studio_handoff.py",
    "r8connected": "scripts/studio_smoke.py",
    "r8rollback": "scripts/studio_smoke.py --rollback",
    "r9browser": "scripts/verify_jobs.py --check browser",
    "r9recovery": "scripts/verify_jobs.py --check recovery",
    "r9celery": "scripts/verify_jobs.py --check celery",
    "r10eval": "scripts/evaluate_automations.py",
    "r10verify": "scripts/verify_occurrences.py",
    "r10builder": "scripts/verify_builder.py",
    "r10demo": "scripts/automation_demo.py",
    "r10back": "scripts/automation_demo.py --rollback",
    "r11eval": "scripts/evaluate_reports.py",
    "r11journey": "scripts/student_journey.py",
    "r11back": "scripts/student_journey.py --rollback",
    "identity": "scripts/student_identity.py",
    "listings_csv": "scripts/verify_csv.py",
    "workbench_lock": "scripts/workbench_lock.py",
    "private_trace": "scripts/verify_trace.py",
    "assistant_stream": "scripts/verify_stream.py",
    "personal_restart": "scripts/verify_personal.py",
    "connected_journey": "scripts/verify_connected_journey.py",
    "extension_contract": "scripts/verify_extension.py --contract",
    "process": "scripts/verify_member_worker.py",
}
QUICK = ["rank-original", "rank-development", "rank-held_out", "rank-end-to-end"]
SMOKE = ["r1_correctness", "r12_identity", "r12_worker", "r12_diagnostics", "r11_analytics"]
FORMATTING = {
    "backend/app/dashboard/product.py",
    "backend/app/intelligence/local_tailoring.py",
    "backend/app/repositories/planning.py",
    "backend/tests/test_local_qwen.py",
    "backend/tests/test_opportunity_api.py",
    "backend/tests/test_v2_baseline.py",
    "scripts/v2_baseline.py",
    "scripts/v2_performance.py",
}
PY = [sys.executable, "-B"]


def dump(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False), "utf8")
    temp.replace(path)


def eligible(authorized_temporal_pairs):
    # An experiment also needs a separate independent test cohort. Never ingest
    # the synthetic fixtures as observed feedback.
    return dict(
        authorized_temporal_pairs=authorized_temporal_pairs,
        eligible=False,
        reason="missing_independent_temporal_cohort"
        if authorized_temporal_pairs
        else "no_authorized_feedback",
        fallback="unchanged_default",
    )


def python_suite(output, quick):
    import pytest

    baseline.OUTPUT = output
    baseline.initialize()
    paths = ["backend/tests/test_" + p + ".py" for p in SMOKE] if quick else ["backend/tests"]
    with tempfile.TemporaryDirectory(dir=output) as folder:
        dest = Path(folder) / "results.xml"
        result = pytest.main(
            ["-q", "-ra", "--tb=short", *paths, "--junitxml=" + str(dest)],
            plugins=[baseline.CollectionReport()],
        )
        if dest.exists():
            s = ElementTree.parse(dest).find("testsuite")
            counts = {k: int(s.attrib[k]) for k in ("tests", "failures", "errors", "skipped")}
            counts["passed"] = counts["tests"] - sum(
                counts[k] for k in ("failures", "errors", "skipped")
            )
            dump(output / "pytest.json", counts)
        return int(result)


def child(name):
    folder = os.environ["CAREERPILOT_EVAL_RUN"]
    if not re.fullmatch(r"eval-[a-f0-9]{10}", folder):
        return 2
    output = ROOT / "private" / folder
    if output.resolve() != output or not output.is_dir():
        return 2
    attempts = 0

    def guard(event, args):
        nonlocal attempts
        if (
            event in ("socket.connect", "socket.sendto")
            and isinstance(args[1], tuple)
            and args[1][0] not in ("127.0.0.1", "localhost", "::1")
        ):
            attempts += 1
            raise PermissionError("offline")

    sys.addaudithook(guard)
    try:
        if name in ("pytest", "smoke-tests"):
            return python_suite(output, name == "smoke-tests")
        if name == "r9celery":
            optional = ROOT / "private/remaining/opt/Lib/site-packages"
            if optional.is_dir() and optional.resolve() == optional:
                sys.path.append(str(optional))
            if not all(importlib.util.find_spec(v) for v in ("celery", "redis")):
                return 77
        if name == "benchmark":
            sys.argv = ["benchmark"]
            runpy.run_module("app.workbench.benchmark", run_name="__main__")
        else:
            sys.argv = TASKS[name].format(stamp=folder[5:]).split()
            if name == "assistant":
                original = ROOT / "private/v2-r6"
                if original.resolve() != original:
                    raise ValueError("unsafe R6 directory")
                prior = set(original.glob("assistant-*.json"))
            runpy.run_path(sys.argv[0], run_name="__main__")
            if name == "assistant":
                (created,) = set(original.glob("assistant-*.json")) - prior
                if created.resolve() != created:
                    raise ValueError("unsafe R6 result")
                data = json.loads(created.read_text("utf8"))
                dump(
                    output / "assistant-summary.json",
                    dict(
                        cases=len(data["results"]),
                        metrics=data["metrics"],
                        real_inference=data["real_inference"],
                        graph=data["graph"],
                        skipped=len(data["skipped"])
                        if isinstance(data["skipped"], (list, dict))
                        else data["skipped"],
                    ),
                )
    finally:
        dump(output / (name + ".network.json"), attempts)
    return 0


def metrics(folder, name):
    if name.startswith("rank-"):
        data = json.loads((folder / (name[5:] + ".json")).read_text("utf8"))
        if name == "rank-original":
            return {
                k: data[k] for k in ("held_queries", "held_pairs", "archive_recomputed", "rerun")
            }
        if name == "rank-end-to-end":
            checks = data["checks"]
            return dict(
                cases=len(checks),
                listings_per_case=19,
                review_policy=checks[0]["info"]["totals"],
                hard_promotions=sum(c["hard_promotions"] for c in checks),
                hard_conflicts=8 * len(checks),
                false_exclusions=sum(c["false_exclusions"] for c in checks),
                expected_matches=sum(11 if c["policy"] == "include" else 4 for c in checks),
                median_ms=statistics.median(c["ms"] for c in checks),
            )
        summary = data["summary"]
        for method, v in summary.items():
            rows = [q for q in data["queries"] if q["method"] == method and "metrics" in q]
            slots = [item for q in rows for item in q["ids"][:3]]
            v.update(
                queries=len(rows),
                unique_top3=len(set(slots)),
                returned_slots=len(slots),
                denominators={
                    k: sum(q["metrics"][k] is not None for q in rows) for k in rows[0]["metrics"]
                },
            )
        return dict(
            summary=summary,
            measured=data["available"],
            unavailable=sorted(
                {"keyword", "bm25", "minilm", "hybrid", "rrf"} - set(data["available"])
            ),
        )
    if name == "assistant":
        return json.loads((folder / "assistant-summary.json").read_text("utf8"))
    if name in ("pytest", "smoke-tests"):
        return json.loads((folder / "pytest.json").read_text("utf8"))
    if name == "vitest":
        data = json.loads((folder / "vitest.json").read_text("utf8"))
        return {
            k: data[k]
            for k in ("numTotalTests", "numPassedTests", "numFailedTests", "numPendingTests")
        }
    return {}


def revision():
    if (ROOT / ".git").exists():
        value = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        changed = subprocess.run(["git", "diff", "--quiet", "HEAD"]).returncode
        return value + ("-modified" if changed else "")
    return "manifest-" + hashlib.sha256((ROOT / "RELEASE_MANIFEST.json").read_bytes()).hexdigest()


def run(quick):
    os.chdir(ROOT)
    os.environ.pop("TEST_DATABASE_URL", None)
    env = baseline.clean_environment()
    env.update(
        npm_config_offline="true",
        npm_config_audit="false",
        npm_config_fund="false",
        npm_config_update_notifier="false",
        CI="1",
    )
    private = ROOT / "private"
    if private.resolve() != private:
        raise ValueError("unsafe evidence root")
    output = private / ("eval-" + secrets.token_hex(5))
    output.mkdir(parents=True)
    env["CAREERPILOT_EVAL_RUN"] = output.name
    os.environ.clear()
    os.environ.update(env)
    report = dict(
        version=1,
        revision=revision(),
        mode="quick" if quick else "full",
        provider="offline synthetic and recorded fixtures",
        hosted_inference=0,
        external_attempts=0,
        optional_models="disabled, no inference requested",
        independent_review="unavailable",
        learning_to_rank=eligible(0),
        python=sys.version.split()[0],
        results={},
        complete=False,
    )
    print(output.relative_to(ROOT) / "report.json", flush=True)
    dest = output / "report.json"
    dump(dest, report)
    start = time.perf_counter()
    lock = Lock()

    def check(name, args, *, frontend=False, worker=False, url=None, optional=False):
        since = time.perf_counter()
        print("Running", name, flush=True)
        item = dict(status="failed", invocations=1)
        with lock:
            report["results"][name] = item
        try:
            settings = env.copy()
            if url:
                settings.update(
                    dict.fromkeys(
                        (
                            "TEST_DATABASE_URL",
                            "DATABASE_URL",
                            "BROWSER_TEST_DATABASE_URL",
                            "OUTREACH_DATABASE_URL",
                            "PILOT_DATABASE_URL",
                        ),
                        url,
                    )
                )
            p = subprocess.run(
                args,
                cwd=ROOT / "frontend" if frontend else ROOT,
                env=settings,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            raw = p.stdout.decode("utf8", "replace")
            item["exit"] = p.returncode
            if worker:
                attempts = json.loads((output / (name + ".network.json")).read_text("utf8"))
                with lock:
                    report["external_attempts"] += attempts
                item["outside"] = attempts
                if attempts:
                    raise AssertionError("offline boundary")
            if name == "format":
                paths = {
                    line.split(":")[0].replace("\\", "/")
                    for line in raw.splitlines()
                    if "unformatted:" in line
                }
                item["known"] = len(paths & FORMATTING)
                if p.returncode == 1 and paths and paths <= FORMATTING and "error:" not in raw:
                    item["status"] = "known_findings"
                    return
            if name == "playwright":
                counts = re.findall(r"\b(\d+) passed\b", raw)
                if counts:
                    item["passed"] = int(counts[-1])
            if name in ("pytest", "smoke-tests"):
                item["starlette_warning"] = "StarletteDeprecationWarning" in raw
            if p.returncode == 77 and optional:
                item["status"] = "unavailable"
            elif p.returncode == 0:
                item.update(metrics(output, name))
                if name == "rank-end-to-end":
                    assert (
                        item["review_policy"] == dict(matches=4, review=7, excluded=8)
                        and not item["hard_promotions"]
                        and not item["false_exclusions"]
                    )
                if name == "assistant":
                    assert item["cases"] == 50 and item["real_inference"] == 0
                if name == "playwright":
                    assert item.get("passed", 0) >= 15
                item["status"] = "passed"
            else:
                item["locations"] = [
                    re.split(r"[/\\]", x)[-1]
                    for x in re.findall(r"[\w./\\-]+\.py[\":, ]+(?:line )?\d+", raw)[-5:]
                ]
                item["locations"] = [
                    re.sub(r"[^a-zA-Z0-9_.: ]", "", x)[:90] for x in item["locations"]
                ]
                if name in ("pytest", "smoke-tests") and (output / "pytest.json").exists():
                    item.update(metrics(output, name))
        except (FileNotFoundError, ModuleNotFoundError):
            item["status"] = "missing"
        except Exception as e:
            item["reason"] = type(e).__name__
        finally:
            item["seconds"] = round(time.perf_counter() - since, 3)
            with lock:
                dump(dest, report)
            print(name, item["status"], item["seconds"], flush=True)

    def suite(name, url=None):
        check(
            name,
            [*PY, __file__, "--child", name],
            worker=True,
            url=url,
            optional=name == "r9celery",
        )

    check("ruff", [*PY, "-m", "ruff", "check", "backend", "scripts"])
    check(
        "format",
        [
            *PY,
            "-m",
            "ruff",
            "format",
            "--check",
            "--output-format",
            "concise",
            "backend",
            "scripts",
        ],
    )
    check("capability-matrix", [*PY, "scripts/capability_status.py"])
    check("legacy", ["node", "backend/tests/workspace_language.cjs"])
    check("capture", ["node", "backend/tests/capture.mjs"])
    suite("benchmark")
    if not quick:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm") or "npm"
        for label in ("lint", "format:check", "typecheck", "build"):
            check(label, [npm, "run", label], frontend=True)
        check(
            "vitest",
            [
                npm,
                "run",
                "test",
                "--",
                "--reporter=json",
                "--outputFile=" + str(output / "vitest.json"),
            ],
            frontend=True,
        )
        check(
            "playwright",
            [npm, "run", "test:e2e", "--", "--reporter=list", "--output=" + str(output / "e2e")],
            frontend=True,
        )

    def regression():
        try:
            with (
                tempfile.TemporaryDirectory(dir=private, prefix="qa-") as folder,
                cluster(Path(folder), 55436, volatile=True) as url,
            ):
                suite("smoke-tests" if quick else "pytest", url)
        except Exception as e:
            with lock:
                report["results"]["disposable_postgres"] = dict(
                    status="missing" if isinstance(e, FileNotFoundError) else "failed",
                    reason=type(e).__name__,
                )

    with ThreadPoolExecutor(max_workers=1) as pool:
        regression_run = pool.submit(regression)
        for name in QUICK if quick else TASKS:
            suite(name)
        regression_run.result()
    report["seconds"] = round(time.perf_counter() - start, 2)
    report["complete"] = True
    states = {v["status"] for v in report["results"].values()}
    report["exit"] = 1 if "failed" in states else 2 if "missing" in states else 0
    dump(dest, report)
    print(output.relative_to(ROOT) / "report.json", report["exit"], flush=True)
    return report["exit"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--quick", action="store_true")
    modes.add_argument("--full", action="store_true")
    modes.add_argument(
        "--child", choices=[*TASKS, "pytest", "smoke-tests", "benchmark"], help=argparse.SUPPRESS
    )
    options = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 11):
        raise SystemExit(2)
    raise SystemExit(child(options.child) if options.child else run(options.quick))
