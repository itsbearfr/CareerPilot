"""One explicitly approved passive batch. Default is dry-run with zero network calls."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.browser.passive import run  # noqa: E402
from app.browser.supervised import OwnedJob  # noqa: E402

JOURNAL = ROOT / "private/phase5d_dynamic/approved_batch.json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute-approved", action="store_true")
    parser.add_argument("--owned-child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.owned_child:
        if sys.stdin.readline().strip() != "APPROVED_PASSIVE_BATCH":
            return 2
        result = run(JOURNAL, watchdog=True)
        return 0 if result["status"] == "completed_no_replay" else 4
    if not args.execute_approved:
        print(json.dumps({"mode": "dry_run", "requests": 0, "existing_journal": JOURNAL.exists()}))
        return 0
    if JOURNAL.exists():
        print("Existing batch: replay refused; do not reset the journal.")
        return 2
    job = OwnedJob()
    process = None
    try:
        process = subprocess.Popen(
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
            job.assign(process)
        except Exception:
            process.kill()
            process.wait(timeout=5)
            raise
        try:
            process.communicate(b"APPROVED_PASSIVE_BATCH\n", timeout=180)
        except subprocess.TimeoutExpired:
            job.terminate()
            process.wait(timeout=5)
            print("Owned-process deadline reached; no replay.")
            return 3
        print(json.dumps({"exit_code": process.returncode, "journal": str(JOURNAL)}))
        return process.returncode
    finally:
        job.close()


if __name__ == "__main__":
    raise SystemExit(main())
