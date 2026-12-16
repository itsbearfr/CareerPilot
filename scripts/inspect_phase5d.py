"""Default offline preflight; explicit flag consumes the single approved inspection batch."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.browser.inspection import MANIFEST, URLS, run_batch  # noqa: E402
from app.browser.supervised import OwnedJob  # noqa: E402

JOURNAL = ROOT / "private/phase5d/approved_static_batch.json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute-approved-static", action="store_true")
    parser.add_argument("--owned-child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.owned_child:
        if sys.stdin.readline().strip() != "APPROVED_STATIC_BATCH":
            return 2
        run_batch(JOURNAL, watchdog=True)
        return 0
    if not args.execute_approved_static:
        print(
            json.dumps(
                {
                    "mode": "dry_run",
                    "targets": len(URLS),
                    "network_requests": 0,
                    "existing_batch": JOURNAL.exists(),
                    "plan": str(MANIFEST),
                }
            )
        )
        return 0
    if JOURNAL.exists():
        print("Existing batch: replay refused. Do not reset its journal.")
        return 2
    # The gated child cannot open a network connection before ownership is established.
    job = OwnedJob()
    process = None
    try:
        process = subprocess.Popen(
            [sys.executable, __file__, "--owned-child"],
            cwd=ROOT,
            env={
                k: v
                for k, v in os.environ.items()
                if k
                in {
                    "SystemRoot",
                    "SYSTEMROOT",
                    "WINDIR",
                    "TEMP",
                    "TMP",
                    "PATH",
                    "USERPROFILE",
                    "LOCALAPPDATA",
                    "COMSPEC",
                    "PATHEXT",
                }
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
            process.communicate(b"APPROVED_STATIC_BATCH\n", timeout=900)
        except subprocess.TimeoutExpired:
            job.terminate()
            process.wait(timeout=5)
            print("Batch watchdog stopped only owned processes; journal retained, no retry.")
            return 3
        print(json.dumps({"exit_code": process.returncode, "journal": str(JOURNAL)}))
        return process.returncode
    finally:
        job.close()  # Includes any orphaned Chromium descendants, never unrelated processes.


if __name__ == "__main__":
    raise SystemExit(main())
