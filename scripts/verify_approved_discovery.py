"""Default dry-run. Two separately approved one-use read batches; no browser startup."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.adapters.controlled_verification import api_smoke, inventory  # noqa: E402
from app.browser.supervised import OwnedJob  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("proposal", choices=["api", "inventory"])
    parser.add_argument("--execute-approved", action="store_true")
    parser.add_argument("--owned-child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    journal = ROOT / "private/phase5d_followup" / (args.proposal + ".json")
    if args.owned_child:
        if sys.stdin.readline().strip() != "APPROVED_" + args.proposal:
            return 2
        {"api": api_smoke, "inventory": inventory}[args.proposal](journal)
        return 0
    if not args.execute_approved:
        print(
            json.dumps(
                {
                    "mode": "dry_run",
                    "proposal": args.proposal,
                    "requests": 0,
                    "journal_exists": journal.exists(),
                }
            )
        )
        return 0
    if journal.exists():
        print("Existing proposal journal: replay refused; do not reset it.")
        return 2
    job = OwnedJob()
    process = None
    try:
        process = subprocess.Popen(
            [sys.executable, __file__, args.proposal, "--owned-child"],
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
            job.assign(process)
        except Exception:
            process.kill()
            process.wait(timeout=5)
            raise
        try:
            process.communicate(("APPROVED_" + args.proposal + "\n").encode(), timeout=120)
        except subprocess.TimeoutExpired:
            job.terminate()
            process.wait(timeout=5)
            print("Owned-process deadline reached; no retry, journal retained.")
            return 3
        print(
            json.dumps(
                {
                    "exit_code": process.returncode,
                    "proposal": args.proposal,
                    "journal": str(journal),
                }
            )
        )
        return process.returncode
    finally:
        job.close()


if __name__ == "__main__":
    raise SystemExit(main())
