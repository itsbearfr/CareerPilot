"""One disposable, synthetic workbench. Never connects to a supplied database."""

import argparse
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from v2_baseline import ROOT, clean_environment

PORT = 45438


def binaries():
    location = ROOT / "private/phase2/runtime/pgsql/bin"
    if not (location / "pg_ctl.exe").exists():
        found = shutil.which("pg_ctl")
        if not found:
            raise ValueError("PostgreSQL 17 binaries required on PATH")
        location = Path(found).resolve().parent
    return location


@contextmanager
def cluster(folder, port=PORT, *, volatile=False):
    import psycopg

    base = binaries()
    data = folder / "data"
    password = secrets.token_hex(24)
    pw = folder / "pw"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))

    def pg(name, *args):
        command = base / (name + ".exe" if os.name == "nt" else name)
        subprocess.run(
            [str(command), *map(str, args)],
            check=True,
            timeout=90,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    pw.write_text(password + "\n", "ascii")
    pg(
        "initdb",
        "-D",
        data,
        "-U",
        "phase0_test",
        "-A",
        "scram-sha-256",
        "--pwfile",
        pw,
        "--locale=C",
        "--encoding=UTF8",
    )
    pw.unlink()
    flags = f"-p {port} -h 127.0.0.1 -c log_min_error_statement=panic"
    if volatile:
        flags += " -F -c synchronous_commit=off -c full_page_writes=off"
    if os.name != "nt":
        flags += " -c unix_socket_directories=''"
    try:
        pg("pg_ctl", "-D", data, "-w", "-l", folder / "server.log", "-o", flags, "start")
        with psycopg.connect(
            user="phase0_test",
            password=password,
            host="127.0.0.1",
            port=port,
            dbname="postgres",
            connect_timeout=5,
            autocommit=True,
        ) as db:
            if (
                Path(db.execute("SHOW data_directory").fetchone()[0]).resolve() != data
                or db.info.server_version // 10000 != 17
            ):
                raise ValueError("unexpected_server")
            db.execute("CREATE DATABASE careerpilot_test")
            db.execute("COMMENT ON DATABASE careerpilot_test IS 'careerpilot-phase0-disposable'")
        yield f"postgresql+psycopg://phase0_test:{password}@127.0.0.1:{port}/careerpilot_test"
    finally:
        if (data / "postmaster.pid").exists():
            pg("pg_ctl", "-D", data, "-w", "stop", "-m", "fast")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Run startup checks then exit")
    parser.add_argument("--referrals", action="store_true", help="Include local referral previews")
    parser.add_argument(
        "--smoke", action="store_true", help="Test local features using installed Chromium"
    )
    parser.add_argument(
        "--recorded-boards",
        action="store_true",
        help="Opt into offline recorded source refresh in Discover",
    )
    parser.add_argument(
        "--jobs", choices=["inline", "local"], help="Opt in to offline workspace jobs"
    )
    args = parser.parse_args()
    os.chdir(ROOT)
    if (ROOT / ".env").exists() or not (ROOT / "frontend/dist/index.html").is_file():
        raise ValueError("build_frontend_in_clean_checkout_first")
    os.environ.pop("TEST_DATABASE_URL", None)
    env = clean_environment()
    os.environ.clear()
    os.environ.update(env)
    if args.jobs:
        os.environ["CAREERPILOT_LOCAL_JOBS"] = args.jobs
    if args.referrals:
        os.environ["CAREERPILOT_LOCAL_REFERRALS"] = "1"
    sys.path.insert(0, str(ROOT / "backend"))
    folder = ROOT / "private"
    folder.mkdir(exist_ok=True)
    if folder.resolve().parent != ROOT.resolve():
        raise ValueError("local_folder_required")
    with tempfile.TemporaryDirectory(prefix="desk-", dir=folder) as tmp:
        work = Path(tmp).resolve()
        if work.parent != folder.resolve():
            raise ValueError("unexpected_path")
        with cluster(work) as url:
            for key in (
                "TEST_DATABASE_URL",
                "DATABASE_URL",
                "BROWSER_TEST_DATABASE_URL",
                "OUTREACH_DATABASE_URL",
                "PILOT_DATABASE_URL",
            ):
                os.environ[key] = url
            import uvicorn
            from alembic import command
            from alembic.config import Config
            from app.dashboard.api import create_dashboard
            from app.profiles.database import upgrade
            from app.workbench.boards import offline_boards
            from sqlalchemy import create_engine, text

            engine = create_engine(url, hide_parameters=True)
            try:
                with engine.connect() as db:
                    if (
                        Path(db.scalar(text("SHOW data_directory"))).resolve() != work / "data"
                        or db.scalar(text("select current_database()")) != "careerpilot_test"
                    ):
                        raise ValueError("disposable_database_required")
                for ini in (
                    "alembic.ini",
                    "browser_alembic.ini",
                    "outreach_alembic.ini",
                    "pilot_alembic.ini",
                ):
                    command.upgrade(Config(str(ROOT / ini)), "head")
                upgrade(engine)
                token = secrets.token_urlsafe(40)
                app = create_dashboard(
                    engine,
                    token,
                    port=8017,
                    catalog=[],
                    assistant_config={"storage_root": work / "documents"},
                    boards=offline_boards() if args.recorded_boards else None,
                    profiles_enabled=True,
                    aurora_enabled=True,
                    aurora_connected=True,
                )
                if args.smoke:
                    from workbench_smoke import run

                    run(app, token, args.referrals)
                    return
                if args.check:
                    print("Disposable workbench initialized.")
                    return
                launch = work / "OPEN.html"
                launch.write_text(
                    '<meta name="referrer" content="no-referrer">'
                    f'<a href="http://127.0.0.1:8017/#{token}">Open local demo</a>',
                    "utf8",
                )
                print("Open", launch, "then visit http://127.0.0.1:8017/v2/ in the same browser.")
                print("Synthetic use only. Ctrl+C stops this demo and discards its database.")
                uvicorn.run(app, host="127.0.0.1", port=8017, access_log=False, log_level="warning")
            finally:
                engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Demo stopped.", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
