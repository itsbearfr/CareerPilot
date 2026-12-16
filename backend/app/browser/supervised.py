"""Windows-owned job watchdog. Assign a gated child before it may launch Chromium."""

import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes as w
from pathlib import Path


class OwnedJob:
    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("windows_job_supervision_required")
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "CreateJobObjectW": ([w.LPVOID, w.LPCWSTR], w.HANDLE),
            "SetInformationJobObject": ([w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD], w.BOOL),
            "AssignProcessToJobObject": ([w.HANDLE, w.HANDLE], w.BOOL),
            "TerminateJobObject": ([w.HANDLE, w.UINT], w.BOOL),
            "QueryInformationJobObject": (
                [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPVOID],
                w.BOOL,
            ),
            "CloseHandle": ([w.HANDLE], w.BOOL),
        }
        for name, (args, result) in signatures.items():
            f = getattr(self.api, name)
            f.argtypes, f.restype = args, result

        class Basic(ctypes.Structure):
            _fields_ = [
                ("user", ctypes.c_int64),
                ("job", ctypes.c_int64),
                ("flags", w.DWORD),
                ("min", ctypes.c_size_t),
                ("max", ctypes.c_size_t),
                ("active", w.DWORD),
                ("affinity", ctypes.c_size_t),
                ("priority", w.DWORD),
                ("scheduling", w.DWORD),
            ]

        class Extended(ctypes.Structure):
            _fields_ = [
                ("basic", Basic),
                ("io", ctypes.c_uint64 * 6),
                ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t),
                ("peak_process", ctypes.c_size_t),
                ("peak_job", ctypes.c_size_t),
            ]

        self.handle = self.api.CreateJobObjectW(None, None)
        if not self.handle:
            raise RuntimeError("worker_job_creation_failed")
        limits = Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; no breakaway flags.
        if not self.api.SetInformationJobObject(
            self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            self.close()
            raise RuntimeError("worker_job_configuration_failed")

    def assign(self, process):
        # Popen retains the exact child process handle; never enumerate PIDs/process names.
        if not self.api.AssignProcessToJobObject(self.handle, int(process._handle)):
            raise RuntimeError("worker_job_assignment_failed")

    def terminate(self):
        if not self.api.TerminateJobObject(self.handle, 91):
            raise RuntimeError("worker_job_termination_failed")

    def counts(self):
        class Accounting(ctypes.Structure):
            _fields_ = [
                ("times", ctypes.c_int64 * 4),
                ("faults", w.DWORD),
                ("total", w.DWORD),
                ("active", w.DWORD),
                ("terminated", w.DWORD),
            ]

        info = Accounting()
        if not self.api.QueryInformationJobObject(
            self.handle, 1, ctypes.byref(info), ctypes.sizeof(info), None
        ):
            raise RuntimeError("worker_job_accounting_failed")
        return {"owned_processes_total": info.total, "owned_processes_active": info.active}

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def run_owned(sessions, job_id, *, timeout=75, test_fault="none"):
    from app.browser.control import isolated
    from app.browser.submission import complete
    from app.browser.worker import need

    need(
        1 <= timeout <= 90 and test_fault in {"none", "hang", "exit_after_accept"},
        "invalid_worker_watchdog",
    )
    with sessions() as s:
        isolated(s)
        url = s.get_bind().url.render_as_string(hide_password=False)
    root = Path(__file__).resolve().parents[3]
    env = {**os.environ, "PYTHONPATH": str(root / "backend"), "BROWSER_TEST_DATABASE_URL": url}
    job = OwnedJob()
    process = None
    timed_out = False
    try:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.browser.supervised", job_id, test_fault],
            cwd=root,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            job.assign(process)
        except Exception:
            # Child is still blocked on stdin: no browser or descendants exist yet.
            process.kill()
            process.wait(timeout=5)
            raise
        try:
            stdout, _ = process.communicate(b"local-test-go\n", timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            job.terminate()
            stdout, _ = process.communicate(timeout=5)
        counts = job.counts()
        # Also clean up surviving descendants after an abrupt parent exit, scoped to this job.
        if counts["owned_processes_active"]:
            job.terminate()
            until = time.monotonic() + 5
            while job.counts()["owned_processes_active"] and time.monotonic() < until:
                time.sleep(0.02)
        counts = job.counts()
        events = [json.loads(line) for line in stdout.decode().splitlines() if line.startswith("{")]
        claim = next((e["claim"] for e in events if "claim" in e), None)
        interrupted = timed_out or process.returncode != 0
        if interrupted and claim:
            complete(sessions, claim, "uncertain", reason="mock_worker_terminated")
        return {
            "timed_out": timed_out,
            "returncode": process.returncode,
            "browser_started": any(e.get("browser_started") for e in events),
            "interrupted": interrupted,
            "real_actions": 0,
            **counts,
        }
    finally:
        # Kill-on-close contains unexpected parent exceptions too, without touching other jobs.
        job.close()
        if process and process.poll() is None:
            process.wait(timeout=5)


def child():
    # This gate MUST precede imports/launches that can create application/browser processes.
    if sys.stdin.buffer.readline() != b"local-test-go\n":
        return 2
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.browser import submission
    from app.browser.mock_portal import MockPortal
    from app.browser.worker import start

    engine = create_engine(
        os.environ["BROWSER_TEST_DATABASE_URL"],
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
    sessions = sessionmaker(engine)
    try:
        work = start(sessions, sys.argv[1])
        if work is None:
            return 0
        if work["request"].get("mock_approval") is None:
            raise RuntimeError("mock_submission_job_required")
        print(json.dumps({"claim": work}), flush=True)
        original = MockPortal.__enter__

        def entered(self):
            result = original(self)
            print(json.dumps({"browser_started": True}), flush=True)
            if sys.argv[2] == "hang":
                while True:
                    time.sleep(1)
            return result

        MockPortal.__enter__ = entered
        if sys.argv[2] == "exit_after_accept":
            submission.complete = lambda *a, **k: os._exit(23)
        submission.run_work(sessions, work)
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(child())
