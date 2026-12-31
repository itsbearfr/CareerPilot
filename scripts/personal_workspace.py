"""Opt-in single-user Aurora. No operator environment, automatic preparation or provider."""

import argparse
import os
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from benchmark_ingestion import initialize
from board_smoke import ORIGIN, serving
from student_identity import URL_KEYS, offline


def environment():
    private = initialize()
    for key in (*URL_KEYS, "DISCOVERY_API_KEY"):
        os.environ.pop(key, None)
    os.environ.update(
        CAREERPILOT_AGENDA="1",
        CAREERPILOT_REPORTS="1",
        CAREERPILOT_PREPARATION="1",
        CAREERPILOT_LOCAL_JOBS="inline",
        CAREERPILOT_AURORA_CONVERSATION="1",
    )
    return private


@contextmanager
def database(port, passfile):
    from app.dashboard.personal import NAME, ROLE, require
    from sqlalchemy import URL, create_engine
    from sqlalchemy.pool import NullPool

    require(
        1024 <= port <= 65535
        and passfile.is_absolute()
        and passfile.resolve() == passfile
        and passfile.is_file()
        and passfile.stat().st_size <= 4096
    )
    url = URL.create(
        "postgresql+psycopg", host="127.0.0.1", port=port, username=ROLE, database=NAME
    )
    engine = create_engine(
        url,
        connect_args={"connect_timeout": 5, "passfile": str(passfile)},
        poolclass=NullPool,
        hide_parameters=True,
    )
    try:
        yield engine
    finally:
        engine.dispose()


def installed_browser():
    """Only use an existing machine browser from a standard Windows installation."""
    for executable in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    ):
        if executable.is_file() and executable.resolve() == executable:
            return str(executable)
    raise RuntimeError("installed_browser_required")


@contextmanager
def window(host, token, blocked, *, headless, extension=False, desktop=False):
    from benchmark_ingestion import ROOT
    from extension_profile import isolated_extension
    from playwright.sync_api import sync_playwright

    def guard(route):
        if extension and route.request.url.startswith(prefix):
            return route.continue_()
        parts = urlsplit(route.request.url)
        if parts.scheme == "http" and parts.netloc == "127.0.0.1:8022":
            return route.continue_()
        blocked.append(1)
        return route.abort()

    with serving(host), sync_playwright() as pw, ExitStack() as resources:
        if extension:
            ctx, prefix = resources.enter_context(
                isolated_extension(pw, ROOT / "private", headless=headless)
            )
        else:
            prefix = ""
            options = {"executable_path": installed_browser()} if desktop else {}
            browser = pw.chromium.launch(
                **options,
                headless=headless,
                args=[
                    "--disable-background-networking",
                    "--disable-component-update",
                    "--disable-sync",
                    "--no-first-run",
                    "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                ],
            )
            resources.callback(browser.close)
            ctx = browser.new_context(service_workers="block", no_viewport=desktop and not headless)
        ctx.route("**/*", guard)
        ctx.route_web_socket("**/*", lambda ws: ws.close())
        ctx.add_cookies(
            [dict(name="cp_local", value=token, url=ORIGIN, httpOnly=True, sameSite="Strict")]
        )
        page = ctx.new_page()
        page.goto(ORIGIN + "/v2/")
        if extension:
            selection = ctx.new_page()
            selection.goto(prefix + "capture.html")
            page.bring_to_front()
        yield page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for name in ("check", "prepare", "run"):
        group.add_argument("--" + name, action="store_true")
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--passfile", required=True, type=Path)
    parser.add_argument("--extension", action="store_true", help="Optional private listing handoff")
    parser.add_argument(
        "--ocr", action="store_true", help="Offer English OCR for single scanned PDF pages"
    )
    parser.add_argument(
        "--reranker-manifest-sha256", help="Separately reviewed local model manifest digest"
    )
    args = parser.parse_args()
    if args.ocr and not args.run:
        parser.error("--ocr requires --run")
    if args.extension and not args.run:
        parser.error("--extension requires --run")
    blocked = []
    private = environment()
    offline(blocked)
    from app.dashboard import personal
    from playwright.sync_api import TimeoutError as BrowserTimeout

    root = private / "personal-v1"
    if args.reranker_manifest_sha256 is not None:
        from app.intelligence import cross_encoder

        if not args.run:
            parser.error("The reranker option requires --run")
        os.environ[cross_encoder.FLAG] = args.reranker_manifest_sha256
        if cross_encoder.approved() is None:
            parser.error("No matching approved local reranker. Omit the option for normal search.")
    with database(args.port, args.passfile) as engine:
        if args.prepare:
            personal.prepare(engine, root)
            print("Personal workspace prepared. No services started.")
            return
        with engine.connect() as c:
            personal.check(c, root)
        if args.check:
            from app.dashboard.aurora import BUILD

            personal.require((BUILD / "index.html").is_file())
            print("Personal binding, five schema heads and frontend present.")
            return
        with personal.open_workspace(engine, root) as (host, token):
            if args.ocr:
                (product,) = host.products.values()
                product.state.scan_enabled = True
            with window(host, token, blocked, headless=False, extension=args.extension) as page:
                print(
                    "Private local workspace. Close the tab to end the session. No providers.",
                    flush=True,
                )
                try:
                    page.wait_for_event("close", timeout=8 * 3600 * 1000)
                except BrowserTimeout:
                    pass
    if blocked:
        raise PermissionError
    print("Session stopped. Local records retained.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Personal workspace unavailable. Check local setup and binding.", file=sys.stderr)
        raise SystemExit(1) from None
