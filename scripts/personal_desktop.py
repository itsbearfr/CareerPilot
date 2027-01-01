"""On-demand Windows launcher for a dedicated, private personal installation."""

import argparse
import os
import re
import secrets
import socket
import subprocess
import sys
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from personal_workspace import database, environment, installed_browser, offline, window
from v2_baseline import ROOT

PORT = 55439
HOME = ROOT.parent
STATE = HOME / "state"
DATA = STATE / "postgres"
BIN = HOME / "runtime/pgsql/bin"
LOGIN = STATE / "personal.pass"
MAINTENANCE = STATE / "maintenance.pass"
ADMIN = "careerpilot_maintenance"
STORE = ROOT / "private/personal-v1"
ERROR = "Check the private installation and try again."


def require(ok):
    if not ok:
        raise RuntimeError("personal_desktop_unavailable")


def stage(message):
    global ERROR
    ERROR = message


def status(message):
    (STATE / "status.txt").write_text(message + "\n", encoding="utf-8")


def validate():
    require(os.name == "nt" and ROOT.name == "app" and ROOT == ROOT.resolve())
    require(sys.prefix and Path(sys.prefix).resolve() == ROOT / ".venv")
    for path in (STATE, BIN, ROOT / "frontend/dist"):
        require(path.is_dir() and path.resolve() == path)
    for path in (DATA, LOGIN, MAINTENANCE, STORE, STATE / "session.lock", STATE / "status.txt"):
        require(path.resolve() == path)
    require((ROOT / "frontend/dist/index.html").is_file() and not (ROOT / ".env").exists())
    require(all((BIN / name).is_file() for name in ("pg_ctl.exe", "postgres.exe", "initdb.exe")))


@contextmanager
def exclusive():
    import msvcrt

    stage("CareerPilot is already open, or the private folder is unavailable.")
    with (STATE / "session.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def check_port(port):
    stage(f"Local port {port} is in use. Close the other session before opening CareerPilot.")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", port))


def pg(program, *args):
    subprocess.run(
        [str(BIN / (program + ".exe")), *map(str, args)],
        check=True,
        cwd=STATE,
        timeout=100,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def create_cluster():
    from app.dashboard.personal import NAME, ROLE

    stage("Setup requires a new empty installation. Existing data was left in place.")
    initial = STATE / "initial.pw"
    require(not any(p.exists() for p in (DATA, STORE, LOGIN, MAINTENANCE, initial)))
    admin = secrets.token_hex(32)
    with MAINTENANCE.open("x", encoding="ascii") as f:
        f.write(f"127.0.0.1:{PORT}:postgres:{ADMIN}:{admin}\n")
    with LOGIN.open("x", encoding="ascii") as f:
        f.write(f"127.0.0.1:{PORT}:{NAME}:{ROLE}:{secrets.token_hex(32)}\n")
    stage("Could not initialize the private PostgreSQL 17 installation.")
    with initial.open("x", encoding="ascii") as f:
        f.write(admin + "\n")
    try:
        pg(
            "initdb",
            "-D",
            DATA,
            "-U",
            ADMIN,
            "-A",
            "scram-sha-256",
            "--pwfile",
            initial,
            "--locale=C",
            "--encoding=UTF8",
            "--data-checksums",
        )
    finally:
        initial.unlink()
    with (DATA / "postgresql.conf").open("a", encoding="ascii") as f:
        f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {PORT}\n")
        f.write("log_min_error_statement = panic\nlog_statement = 'none'\n")
        f.write("log_parameter_max_length_on_error = 0\npassword_encryption = 'scram-sha-256'\n")


def provision():
    import psycopg
    from app.dashboard.personal import NAME, PURPOSE, ROLE
    from psycopg import sql

    stage("Private database creation stopped. Do not overwrite the installation.")
    with psycopg.connect(
        host="127.0.0.1",
        port=PORT,
        dbname="postgres",
        user=ADMIN,
        passfile=str(MAINTENANCE),
        connect_timeout=5,
        autocommit=True,
    ) as db:
        require(Path(db.execute("SHOW data_directory").fetchone()[0]).resolve() == DATA)
        require(db.info.server_version // 10000 == 17)
        require(db.execute("SHOW listen_addresses").fetchone()[0] == "127.0.0.1")
        require(db.execute("SHOW fsync").fetchone()[0] == "on")
        password = LOGIN.read_text("ascii").strip().split(":")[-1]
        db.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(sql.Identifier(ROLE), sql.Literal(password))
        )
        db.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(NAME), sql.Identifier(ROLE)
            )
        )
        db.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(NAME), sql.Literal(PURPOSE)
            )
        )
    with database(PORT, LOGIN) as engine:
        from app.dashboard import personal

        personal.prepare(engine, STORE)


@contextmanager
def started():
    stage("The private database is unavailable. Check the data directory and close other sessions.")
    require((DATA / "PG_VERSION").read_text("ascii").strip() == "17")
    require(LOGIN.is_file() and (DATA / "postgresql.conf").is_file())
    # pg_ctl refuses a running cluster. Only stop after this process successfully started it.
    pg("pg_ctl", "-D", DATA, "-w", "-t", "75", "-l", STATE / "postgres.log", "start")
    try:
        yield
    finally:
        pg("pg_ctl", "-D", DATA, "-w", "-t", "75", "stop", "-m", "fast")


def keep_export(download):
    """Copy only named local exports out of the short-lived browser profile."""
    origin = "http://127.0.0.1:8022"
    name = download.suggested_filename
    require(
        download.url.startswith("blob:" + origin + "/")
        or (download.url == origin + "/api/v2/aurora/events.ics" and name == "review.ics")
    )
    require(
        re.fullmatch(
            r"(?:resume-[0-9]{1,12}\.(?:pdf|docx|tex|txt)|careerpilot-draft\.(?:pdf|docx|tex)"
            r"|CV-v[0-9]{1,12}\.(?:pdf|docx)|careerpilot-diagnostics\.json|(?:careerpilot-event|review)\.ics)",
            name,
        )
    )
    folder = HOME / "exports"
    require(folder.resolve() == folder)
    folder.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder) as stage_dir:
        temp = Path(stage_dir) / "download"
        download.save_as(temp)
        require(temp.is_file() and temp.stat().st_size)
        dest = folder / (datetime.now().strftime("%Y%m%d-%H%M%S-%f-") + name)
        # Atomic, no replacement even if another export has the same timestamp.
        if os.name == "nt":
            temp.rename(dest)  # Windows fails if the destination already exists.
        else:
            os.link(temp, dest)
    return dest


def export_notice(download):
    from playwright.sync_api import Error

    try:
        message = f"Saved to {keep_export(download)}"
    except (Error, RuntimeError, OSError):
        message = "Export unavailable. Check disk space and the private exports folder, then retry."
    try:
        download.page.evaluate(
            """message => {
              const notice = document.createElement('div')
              notice.setAttribute('role', 'status')
              notice.setAttribute('popover', 'manual')
              notice.textContent = message
              document.body.appendChild(notice)
              notice.showPopover()
              setTimeout(() => notice.remove(), 6500)
            }""",
            message,
        )
    except Error:
        # Closing the tab may race a completed file write.
        pass


def backup():
    stage("Close CareerPilot before making a backup. Check free space and the data directory.")
    require(not (DATA / "postmaster.pid").exists())
    require(
        (STORE / ".personal").is_file() and (DATA / "PG_VERSION").read_text("ascii").strip() == "17"
    )
    dest = HOME / "backups"
    require(dest.resolve() == dest)
    dest.mkdir(exist_ok=True)
    name = datetime.now().strftime("personal-%Y%m%d-%H%M%S")
    temp = dest / (name + ".partial")
    with ZipFile(temp, "x", compression=ZIP_DEFLATED, compresslevel=2) as z:
        sources = [DATA, STORE, LOGIN, MAINTENANCE]
        exports = HOME / "exports"
        if exports.exists():
            sources.append(exports)
        for base in sources:
            require(base.exists())
            for path in [base, *base.rglob("*")]:
                require(path.resolve() == path and not path.is_symlink())
                z.write(path, path.relative_to(HOME))
    with ZipFile(temp) as z:
        require(z.testzip() is None)
    temp.rename(dest / (name + ".zip"))


def desktop_matching():
    """The explicit local install marker is separate from the developer model cache."""
    from app.intelligence.semantic import MODEL_REVISION, verified_assets

    os.environ.pop("CAREERPILOT_LOCAL_MINILM", None)
    root = ROOT / "private/models/minilm"
    marker = root / "desktop.enabled"
    try:
        if (
            not marker.is_file()
            or marker.resolve() != marker
            or marker.stat().st_size != 40
            or marker.read_text("ascii") != MODEL_REVISION
        ):
            return False
        verified_assets(root)
    except (OSError, ValueError, RuntimeError):
        return False
    os.environ["CAREERPILOT_LOCAL_MINILM"] = "1"
    return True


def bind_preview(host, preview):
    if preview is None:
        return
    from app.workbench.project_reader import PreparedPreview

    require(type(preview) is PreparedPreview and preview.available())
    (product,) = host.products.values()
    product.state.studio_repository_reader = preview


def main(argv=None, *, preview=None):
    from playwright.sync_api import TimeoutError as BrowserTimeout

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["setup", "check", "verify", "open", "backup"])
    mode = parser.parse_args(argv).mode
    require(preview is None or mode == "open")
    validate()
    environment()
    blocked = []
    offline(blocked)
    from app.dashboard import personal

    if mode in ("open", "verify"):
        desktop_matching()
    with exclusive():
        check_port(PORT)
        if mode == "backup":
            backup()
            status("Backup verified. Keep the backups folder private.")
            return
        check_port(8022)
        stage("A supported local installation of Chrome or Edge is required.")
        installed_browser()
        if mode == "setup":
            create_cluster()
        status("Starting the local workspace.")
        with started():
            if mode == "setup":
                provision()
            stage("The personal database or documents do not match this installation.")
            with database(PORT, LOGIN) as engine:
                with engine.connect() as c:
                    personal.check(c, STORE)
                if mode in ("open", "verify"):
                    stage("The private browser did not open correctly. Close it and try again.")
                    with personal.open_workspace(engine, STORE) as (host, token):
                        bind_preview(host, preview)
                        with window(
                            host, token, blocked, headless=mode == "verify", desktop=True
                        ) as page:
                            page.locator(".side:visible").first.wait_for(timeout=45000)
                            require(page.url.startswith("http://127.0.0.1:8022/v2/"))
                            if mode == "verify":
                                page.locator(".settings-link:visible").first.click()
                                page.wait_for_url("**/#/settings")
                                page.locator('dl[aria-label="Integration permissions"]').wait_for()
                            else:
                                page.on("download", export_notice)
                                status("CareerPilot is open. Close the original tab to stop.")
                                try:
                                    page.wait_for_event("close", timeout=8 * 3600 * 1000)
                                except BrowserTimeout:
                                    pass
        require(not blocked)
        status("Session closed. Personal records retained.")


def launch():
    # The Start menu uses pythonw. Uvicorn checks isatty() on both streams.
    if sys.stdout is None or sys.stderr is None:
        with open(os.devnull, "w", encoding="utf-8") as sink:
            # NUL on Windows identifies as a character device even without a console.
            sink.isatty = lambda: False
            with redirect_stdout(sink), redirect_stderr(sink):
                main()
    else:
        main()


if __name__ == "__main__":
    try:
        launch()
    except Exception:
        if sys.stderr is not None:
            print(ERROR, file=sys.stderr)
        elif os.name == "nt":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, ERROR, "CareerPilot", 0x10)
        raise SystemExit(1) from None
