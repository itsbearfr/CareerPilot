"""Approved pilot runner. One owned process, one immutable budget, no retries."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.adapters.pilot import Pilot  # noqa: E402
from app.browser.supervised import OwnedJob  # noqa: E402

JOURNAL = ROOT / "private/discovery_pilot_v1/journal.json"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--execute-approved", action="store_true")
    p.add_argument("--owned-child", action="store_true", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.owned_child:
        if sys.stdin.readline().strip() != "APPROVED_12_COMPANY_PILOT":
            return 2
        Pilot(JOURNAL).run()
        return 0
    if not a.execute_approved:
        print(json.dumps({"mode": "dry_run", "requests": 0, "maximum_gets": 19}))
        return 0
    if JOURNAL.exists():
        print("Existing journal: replay refused")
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
            child.communicate(b"APPROVED_12_COMPANY_PILOT\n", timeout=600)
        except subprocess.TimeoutExpired:
            job.terminate()
            child.wait(timeout=5)
            print("Owned batch deadline; journal preserved, no retry")
            return 1
        print(json.dumps({"exit_code": child.returncode, "journal": "private/discovery_pilot_v1"}))
        return child.returncode
    finally:
        job.close()


if __name__ == "__main__":
    raise SystemExit(main())
