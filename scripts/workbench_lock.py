"""Offline reproducibility and import checks for the optional workbench overlay."""

import argparse
import importlib.metadata
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "requirements-workbench.in"
LOCK = ROOT / "requirements-workbench.lock"
HASH = re.compile(r"sha256:[a-f0-9]{64}")


def require(valid, message):
    if not valid:
        raise ValueError(message)


def pins(text):
    result = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        require(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*==[a-z0-9.]+", line), "invalid pin")
        name, version = line.split("==")
        require(name not in result, "duplicate pin")
        result[name] = version
    return result


def parse(text):
    bundles = {}
    for line in text.replace("\\\n", " ").splitlines():
        if not line or line.startswith("#"):
            continue
        spec, *options = line.split()
        ((name, version),) = pins(spec).items()
        hashes = [item.removeprefix("--hash=") for item in options]
        require(name not in bundles and hashes, "duplicate or missing hashes")
        require(all(s.startswith("--hash=") for s in options), "invalid option")
        require(all(HASH.fullmatch(s) for s in hashes), "invalid hash")
        require(len(set(hashes)) == len(hashes), "duplicate hash")
        bundles[name] = (version, set(hashes))
    return bundles


def shared():
    result = {}
    with (ROOT / "uv.lock").open("rb") as stream:
        for row in tomllib.load(stream)["package"]:
            if row["source"].get("registry") != "https://pypi.org/simple":
                continue
            files = row.get("wheels", []) + ([row["sdist"]] if "sdist" in row else [])
            result[row["name"]] = (row["version"], {v["hash"] for v in files})
    return result


def validate(specs, packages, common):
    require(set(specs) == set(packages), "pin inventory drift")
    for key, version in specs.items():
        require(packages[key][0] == version, "pin mismatch")
        if key in common:
            require(common[key] == packages[key], "inconsistent shared dependency")
    require({"redis", "celery", "langgraph"} <= set(specs), "missing component")


def reproduce(specs, common, cache):
    """Rebuild from trusted PyPI metadata plus existing project package hashes."""
    require(cache.is_dir(), "cache required")
    with tempfile.TemporaryDirectory() as temp:
        paths = Path(temp)
        source = paths / "more.in"
        output = paths / "extra.txt"
        source.write_text("".join(f"{k}=={v}\n" for k, v in specs.items() if k not in common))
        subprocess.run(
            [
                "uv",
                "pip",
                "compile",
                "--offline",
                "--no-config",
                "--no-python-downloads",
                "--no-build",
                "--default-index",
                "https://pypi.org/simple",
                "--cache-dir",
                str(cache),
                "--python",
                sys.executable,
                "--no-deps",
                "--no-header",
                "--no-annotate",
                "--generate-hashes",
                str(source),
                "-o",
                str(output),
            ],
            check=True,
            timeout=120,
            stdout=subprocess.DEVNULL,
        )
        result = parse(output.read_text())
    result.update({k: common[k] for k in specs if k in common})
    validate(specs, result, common)
    return result


def canonical(packages):
    return "".join(
        f"{name}=={version}" + "".join(" \\\n    --hash=" + h for h in sorted(hashes)) + "\n"
        for name, (version, hashes) in sorted(packages.items())
    )


def installed(specs):
    for key, value in specs.items():
        require(importlib.metadata.version(key) == value, "installed version mismatch: " + key)
    from kombu.transport.redis import Transport
    from langgraph.graph import StateGraph
    from redis import Redis

    sys.path.insert(0, str(ROOT / "backend"))
    from app.workbench.worker import broker

    app, _ = broker(lambda *_: None, domain=lambda *_: None)
    try:
        require(not app.conf.task_always_eager and "local.work" in app.tasks, "worker unavailable")
        require(all([Redis, StateGraph, Transport]), "import failure")
    finally:
        app.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installed", action="store_true")
    parser.add_argument("--cache", type=Path, help="Verify against isolated offline PyPI metadata")
    parser.add_argument("--output", type=Path, help="Write a new candidate for review")
    args = parser.parse_args()
    specs = pins(PINS.read_text())
    common = shared()
    if args.output:
        require(args.cache is not None, "offline cache required")
        built = reproduce(specs, common, args.cache)
        with args.output.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(canonical(built))
        return
    packages = parse(LOCK.read_text())
    validate(specs, packages, common)
    if args.cache:
        require(reproduce(specs, common, args.cache) == packages, "metadata mismatch")
    if args.installed:
        installed(specs)
    print("Workbench pins", len(specs), "hashes", sum(len(v[1]) for v in packages.values()))


if __name__ == "__main__":
    main()
