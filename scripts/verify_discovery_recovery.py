"""Independent owned provider runs. Default dry-run never requests a source."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.adapters.recovery import URLS, run_provider  # noqa: E402
from app.browser.supervised import OwnedJob  # noqa: E402

FOLDER = ROOT / "private/discovery_recovery_v1"


def owned(provider):
    path = FOLDER / (provider + ".json")
    if path.exists():
        return {"provider": provider, "status": "journal_exists_replay_refused"}
    job = OwnedJob()
    try:
        child = subprocess.Popen(
            [sys.executable, __file__, "--owned-child", provider],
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
            child.communicate(("APPROVED_RECOVERY_" + provider + "\n").encode(), timeout=120)
        except subprocess.TimeoutExpired:
            job.terminate()
            child.wait(timeout=5)
            return {"provider": provider, "status": "owned_deadline_no_retry"}
        return {"provider": provider, "exit_code": child.returncode}
    finally:
        job.close()


def independent(executor=owned):
    # A source failure is data, not a prerequisite for the other provider.
    return [executor(provider) for provider in ("lever", "ashby")]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--execute-approved", action="store_true")
    p.add_argument("--owned-child", choices=list(URLS), help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.owned_child:
        if sys.stdin.readline().strip() != "APPROVED_RECOVERY_" + a.owned_child:
            return 2
        run_provider(a.owned_child, FOLDER / (a.owned_child + ".json"))
        return 0
    if not a.execute_approved:
        print(json.dumps({"mode": "dry_run", "requests": 0, "maximum_approved_gets": 3}))
        return 0
    print(json.dumps(independent()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
