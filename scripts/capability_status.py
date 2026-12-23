"""Validate the standalone completion ledger against the immutable R12 denominator."""

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evaluation"
GROUPS = dict(
    offline_verified=57,
    partial=83,
    missing=9,
    disabled=4,
    simulated=19,
    configuration_required=2,
    externally_unverified=8,
)
DISPOSITIONS = {
    "local_implementation",
    "local_connection",
    "local_verification",
    "integration_required",
    "intentionally_disabled",
    "investigation_needed",
}


def unique(pairs):
    value = {}
    for k, v in pairs:
        if k in value:
            raise ValueError("duplicate key")
        value[k] = v
    return value


def read(name):
    return json.loads((DATA / name).read_text("utf8"), object_pairs_hook=unique)


def require(valid, key):
    if not valid:
        raise ValueError("inconsistent coverage " + key)


def public(path):
    p = ROOT / path
    return (
        bool(path)
        and not Path(path).is_absolute()
        and p.resolve() == p
        and p.is_file()
        and not set(p.relative_to(ROOT).parts) & {"private", "audit", ".git", ".."}
    )


def validate(data):
    previous = read("capabilities_r12.json")
    base = previous["capabilities"]
    rows = data["capabilities"]
    mapping = data["requirements"]
    require(len(mapping) == 89 and mapping == previous["requirements"], "requirements")
    require(
        set(base) == set(rows) == set.union(*map(set, mapping.values())) and len(rows) == 182, "IDs"
    )
    require(Counter(v["current"] for v in base.values()) == GROUPS, "denominator")
    for k, v in rows.items():
        orig = base[k]
        current = v["current"]
        require(
            v["original_status"] == orig["current"]
            and v["original_audit"] == orig["original"]
            and v["name"] == orig["capability"],
            k,
        )
        require(
            current in GROUPS
            and v["priority"] in {"P0", "P1", "P2"}
            and v["disposition"] in DISPOSITIONS,
            k,
        )
        require(v["live_enabled"] is False and "live" not in v["verified_modes"], k)
        require(public(v["source"]) and public(v["baseline_test_context"]), k)
        require(
            all(
                v.get(key)
                for key in (
                    "owner",
                    "source",
                    "symbol",
                    "callers",
                    "student_outcome",
                    "reachable",
                    "gap",
                    "evidence",
                    "next_test",
                    "acceptance",
                    "release_impact",
                    "package",
                )
            ),
            k,
        )
        if current == "offline_verified":
            require(v["implementation"] == "local" and "offline" in v["verified_modes"], k)
        if current == "simulated":
            require("synthetic" in v["verified_modes"], k)
        if current != orig["current"]:
            proof = v.get("proof", {})
            require(bool(re.fullmatch("[a-f0-9]{40}", v["last_verified_revision"] or "")), k)
            require(proof.get("result") == "passed" and proof.get("mode") in v["verified_modes"], k)
            require(
                public(proof.get("report", "")) and k in (ROOT / proof["report"]).read_text("utf8"),
                k,
            )
            test = proof.get("test", "")
            require(
                test.startswith(("backend/tests/", "scripts/", "frontend/tests/")) and public(test),
                k,
            )
            require(
                proof.get("assertion") and proof["assertion"] in (ROOT / test).read_text("utf8"), k
            )
            if current == "offline_verified":
                require(proof["mode"] == "offline" and not v["blocked_by"], k)
    for k, issue in data["issues"].items():
        require(
            issue["ids"]
            and set(issue["ids"]) <= rows.keys()
            and all(public(p) for p in issue["evidence"]),
            k,
        )
    return dict(
        requirements=len(mapping),
        capabilities=len(rows),
        current=Counter(v["current"] for v in rows.values()),
        unresolved=[k for k, v in rows.items() if v["current"] != "offline_verified"],
    )


def review(data):
    import tempfile

    private = ROOT / "private/completion"
    require(private.resolve() == private, "private path")
    private.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=private, prefix="review-"))
    rows = data["capabilities"]
    selected = {k: v for k, v in rows.items() if v["original_status"] in {"partial", "missing"}}
    with (folder / "GAP_REGISTER.csv").open("x", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(
            out, fieldnames=["id", *sorted(set.union(*(set(v) for v in selected.values())))]
        )
        writer.writeheader()
        for k, v in selected.items():
            writer.writerow(
                dict(
                    id=k,
                    **{
                        key: json.dumps(t, ensure_ascii=False) if isinstance(t, (dict, list)) else t
                        for key, t in v.items()
                    },
                )
            )
    lines = ["# Original missing entries", ""]
    for k, v in selected.items():
        if v["original_status"] == "missing":
            lines.append(f"- {k} · {v['name']} · {v['package']} · {v['next_test']}")
    lines.extend(["", "## Shared packages and dependencies", ""])
    for package in sorted({v["package"] for v in selected.values()}):
        keys = [k for k, v in selected.items() if v["package"] == package]
        deps = sorted({d for k in keys for d in rows[k]["blocked_by"]})
        lines.append(f"- {package} · {', '.join(keys)} · {', '.join(deps) or 'Local fixtures'}")
    (folder / "REVIEW.md").write_text("\n".join(lines) + "\n", "utf8")
    print(folder.relative_to(ROOT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-review", action="store_true")
    args = parser.parse_args()
    data = read("capabilities_final.json")
    totals = validate(data)
    print(totals["requirements"], totals["capabilities"], dict(totals["current"]))
    if args.private_review:
        review(data)
