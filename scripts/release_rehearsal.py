"""Rehearse only the exact reviewed index, or check the hashes of a standalone tree."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

from v2_baseline import ROOT, SYSTEM_ENV

MANIFEST = "RELEASE_MANIFEST.json"
ALLOWED = "config/publication_allowlist.json"


def paths(root):
    hashes = json.loads((root / MANIFEST).read_bytes())
    assert sorted(hashes) == json.loads((root / ALLOWED).read_bytes())
    for key, expected in hashes.items():
        parts = PurePosixPath(key).parts
        assert (
            key == "/".join(parts)
            and not key.startswith("/")
            and ":" not in key
            and "\\" not in key
        )
        assert not {
            ".git",
            "..",
            "private",
            "node_modules",
            ".venv",
            ".env",
            "MASTER_PROMPT.md",
        }.intersection(parts)
        assert not key.startswith("docs/v2/audit/")
        path = root / key
        assert path.resolve() == path and path.is_file()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, key
    return set(hashes) | {MANIFEST}


def materialize(root):
    # Compare allowlisted bytes to the index before admitting them to the tree.
    entries = (
        subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=ROOT).decode().split("\0")
    )
    index = {}
    for entry in filter(None, entries):
        info, key = entry.split("\t", 1)
        mode, oid, stage = info.split()
        if stage == "0" and mode in {"100644", "100755"}:
            index[key] = oid
    names = paths(ROOT)
    assert root.is_dir() and not any(root.iterdir()) and not root.is_relative_to(ROOT)
    with subprocess.Popen(
        ["git", "cat-file", "--batch"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as git:
        for name in sorted(names):
            oid = index[name].encode()
            git.stdin.write(oid + b"\n")
            git.stdin.flush()
            returned, kind, size = git.stdout.readline().split()
            assert returned == oid and kind == b"blob"
            raw = git.stdout.read(int(size))
            assert git.stdout.read(1) == b"\n"
            assert raw == (ROOT / name).read_bytes(), name
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(raw)
        git.stdin.close()
        assert git.wait(timeout=15) == 0
    assert (
        paths(root)
        == names
        == {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    )
    print(len(names) - 1, "hashes and manifest, no extra files", flush=True)


def rehearsal(root, cache, pg, browsers):
    materialize(root)
    env = {k: v for k, v in os.environ.items() if k.upper() in SYSTEM_ENV}
    env["PATH"] = os.pathsep.join(
        [
            str(pg),
            *(
                s
                for s in env["PATH"].split(os.pathsep)
                if s and not Path(s).resolve().is_relative_to(ROOT)
            ),
        ]
    )
    env.update(
        PYTHONUTF8="1",
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        PLAYWRIGHT_BROWSERS_PATH=str(browsers),
        UV_OFFLINE="1",
        UV_PYTHON_DOWNLOADS="never",
        npm_config_offline="true",
        npm_config_fund="false",
        npm_config_audit="false",
        npm_config_update_notifier="false",
    )

    def call(args, subdir=""):
        print("Running", Path(args[0]).name, args[1], flush=True)
        result = subprocess.run(
            args, cwd=root / subdir, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        text = result.stdout.decode("utf8", "replace")
        if result.returncode:
            # Only tool/package identifiers and source line numbers may leave the temporary tree.
            names = re.findall(
                r"(?:[A-Za-z0-9_@.+-]+\.whl|[A-Za-z0-9_.-]+==[0-9.]+|[A-Za-z0-9_.-]+\.tgz"
                r"|[A-Za-z_0-9]+\.py., line [0-9]+|ENOTCACHED)",
                text,
            )
            print("Local failure", result.returncode, sorted(set(names))[-10:])
            return False
        for line in text.splitlines():
            if line.startswith(
                (
                    "Application instance",
                    "Removed test installation",
                    "Shutdown verified",
                    "Restore matched",
                    "1440 connected",
                    "390 connected",
                    "Independent worker proof passed",
                )
            ):
                print(line)
        return True

    py = str(root / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python"))
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm", path=env["PATH"])
    python_ok = call(
        [
            "uv",
            "sync",
            "--offline",
            "--frozen",
            "--no-install-project",
            "--no-python-downloads",
            "--python",
            sys._base_executable,
            "--link-mode",
            "copy",
            "--extra",
            "assistant",
            "--extra",
            "intelligence",
            "--cache-dir",
            str(cache / "uv"),
        ]
    )
    node_ok = call(
        [npm, "ci", "--offline", "--ignore-scripts", "--cache", str(cache / "npm")], "frontend"
    )
    if node_ok:
        node_ok = call([npm, "run", "build"], "frontend")
    checks = [python_ok, node_ok]
    if python_ok:
        checks.append(
            call(
                [
                    py,
                    "-B",
                    "-c",
                    "import sys,fastapi,sqlalchemy;from pathlib import Path;"
                    "assert Path(sys.prefix).resolve()==Path('.venv').resolve() and "
                    "Path(fastapi.__file__).resolve().is_relative_to("
                    "Path(sys.prefix).resolve())",
                ]
            )
        )
        checks.append(call([py, "-B", "scripts/offline_quality.py", "--quick"]))
        if node_ok:
            checks.append(call([py, "-B", "scripts/rehearse_student.py", "--verify"]))
            checks.append(
                call([py, "-B", "scripts/verify_personal.py", "--browsers", str(browsers)])
            )
            checks.append(call([py, "-B", "scripts/student_journey.py", "--rollback"]))
    paths(root)
    assert not (root / ".git").exists()
    return all(checks)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", action="store_true")
    parser.add_argument("--cache", type=Path, default=ROOT / "private/cache")
    parser.add_argument("--pg-bin", type=Path, default=ROOT / "private/phase2/runtime/pgsql/bin")
    parser.add_argument("--browsers", type=Path, default=ROOT / "private/phase5/browsers")
    args = parser.parse_args()
    if not __debug__ or (ROOT / ".env").exists():
        raise SystemExit(2)
    if not args.stage:
        print(len(paths(ROOT)) - 1, "release hashes match")
        return
    with tempfile.TemporaryDirectory(prefix="cp12-") as tmp:
        dest = Path(tmp).resolve()
        ok = rehearsal(dest, args.cache.resolve(), args.pg_bin.resolve(), args.browsers.resolve())
    assert not dest.exists()
    print("Isolated tree removed", flush=True)
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
