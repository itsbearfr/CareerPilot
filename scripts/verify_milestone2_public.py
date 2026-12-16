"""Execute only the approved 17-GET manifest once, under an owned 600-second watchdog."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.adapters.milestone2 import Batch  # noqa: E402
from app.browser.supervised import OwnedJob  # noqa: E402

JOURNAL = ROOT / "private/milestone2_readiness/public_verification/journal.json"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--execute-approved", action="store_true")
    p.add_argument("--owned-child", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.owned_child:
        if sys.stdin.readline().strip() != "APPROVED_MILESTONE2_17_GET":
            return 2
        Batch(JOURNAL).run()
        return 0
    if not args.execute_approved:
        print("Dry run: zero requests; exact approved manifest maximum 17 GETs")
        return 0
    if JOURNAL.exists():
        print("Existing journal; replay refused")
        return 2
    job = OwnedJob()
    try:
        child = subprocess.Popen(
            [sys.executable, __file__, "--owned-child"],
            cwd=ROOT,
            env={
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "COMSPEC", "PATHEXT"}
            },
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            job.assign(child)
        except Exception:
            child.kill()
            child.wait(timeout=5)
            raise
        try:
            child.communicate(b"APPROVED_MILESTONE2_17_GET\n", timeout=600)
        except subprocess.TimeoutExpired:
            job.terminate()
            child.wait(timeout=5)
            print("Owned deadline reached; preserve journal; no retry")
            return 1
        print(json.dumps({"exit_code": child.returncode, "journal_preserved": True}))
        return child.returncode
    finally:
        job.close()


if __name__ == "__main__":
    raise SystemExit(main())
