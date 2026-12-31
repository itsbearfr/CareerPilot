"""Exercise the Windows launcher against synthetic paths only."""

import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import personal_desktop as launcher

    monkeypatch.setattr(launcher, "HOME", tmp_path.resolve())
    return launcher


def test_no_console_streams_are_available_during_launch(desktop, monkeypatch):
    calls = []

    def serve():
        calls.append((sys.stdout.isatty(), sys.stderr.isatty()))

    monkeypatch.setattr(desktop, "main", serve)
    with monkeypatch.context() as scoped:
        scoped.setattr(sys, "stdout", None)
        scoped.setattr(sys, "stderr", None)
        desktop.launch()
        assert sys.stdout is sys.stderr is None
    assert calls == [(False, False)]


ORIGIN = "http://127.0.0.1:8022"
BLOB = "blob:" + ORIGIN + "/sample"
CALENDAR = ORIGIN + "/api/v2/aurora/events.ics"


def item(source, name, content=b"synthetic"):
    return SimpleNamespace(
        url=source, suggested_filename=name, save_as=lambda dest: dest.write_bytes(content)
    )


@pytest.mark.parametrize(
    ("source", "name"),
    [
        (BLOB, "careerpilot-event.ics"),
        (BLOB, "careerpilot-draft.tex"),
        (BLOB, "careerpilot-draft.pdf"),
        (BLOB, "careerpilot-diagnostics.json"),
        (BLOB, "CV-v2.docx"),
        (BLOB, "resume-42.txt"),
        (CALENDAR, "review.ics"),
    ],
)
def test_private_export_survives_repeated_requests(desktop, source, name):
    first = desktop.keep_export(item(source, name))
    second = desktop.keep_export(item(source, name, b"second"))
    assert first.parent == second.parent == desktop.HOME / "exports"
    assert first.name.endswith("-" + name) and second.name.endswith("-" + name)
    assert first.read_bytes() == b"synthetic" and second.read_bytes() == b"second"


@pytest.mark.parametrize(
    ("source", "name"),
    [
        (BLOB, "../CV-v2.pdf"),
        (BLOB, r"..\CV-v2.pdf"),
        (BLOB, "CV-v2.pdf:ads"),
        (BLOB, "resume-2.exe"),
        (BLOB, "resume-2.txt.exe"),
        (BLOB, "personal.pass"),
        ("blob:" + ORIGIN + ".invalid/sample", "careerpilot-draft.pdf"),
        ("https://example.invalid", "careerpilot-draft.pdf"),
        (CALENDAR, "resume-2.docx"),
        (CALENDAR + "?other", "review.ics"),
    ],
)
def test_reject_unrecognized_exports_before_writing(desktop, source, name):
    with pytest.raises(RuntimeError):
        desktop.keep_export(item(source, name))
    assert not (desktop.HOME / "exports").exists()


def test_no_partial_or_empty_files(desktop):
    def abort(path):
        path.write_bytes(b"incomplete")
        raise OSError

    transfer = item(BLOB, "resume-2.docx", b"")
    with pytest.raises(RuntimeError):
        desktop.keep_export(transfer)
    transfer.save_as = abort
    with pytest.raises(OSError):
        desktop.keep_export(transfer)
    assert list((desktop.HOME / "exports").iterdir()) == []


def test_closed_backup_includes_exports_and_checks_busy_state(desktop, monkeypatch):
    for key in ("DATA", "STORE", "LOGIN", "MAINTENANCE"):
        monkeypatch.setattr(desktop, key, desktop.HOME / key)
    monkeypatch.setattr(desktop, "ERROR", "")
    desktop.DATA.mkdir()
    desktop.STORE.mkdir()
    (desktop.DATA / "PG_VERSION").write_bytes(b"17\n")
    (desktop.STORE / ".personal").write_text("synthetic")
    desktop.LOGIN.write_text("sample")
    desktop.MAINTENANCE.write_text("sample")
    export = desktop.keep_export(item(BLOB, "CV-v1.pdf"))
    busy = desktop.DATA / "postmaster.pid"
    busy.touch()
    with pytest.raises(RuntimeError):
        desktop.backup()
    assert not (desktop.HOME / "backups").exists()
    busy.unlink()
    desktop.backup()
    (archive,) = (desktop.HOME / "backups").iterdir()
    with ZipFile(archive) as saved:
        assert saved.testzip() is None
        assert saved.read("exports/" + export.name) == b"synthetic"
        assert saved.read("STORE/.personal") == b"synthetic"
        assert saved.read("DATA/PG_VERSION") == b"17\n"


def test_identical_timestamp_cannot_replace_an_export(desktop, monkeypatch):
    instant = desktop.datetime.now()
    monkeypatch.setattr(desktop, "datetime", SimpleNamespace(now=lambda: instant))
    first = desktop.keep_export(item(BLOB, "CV-v1.pdf"))
    with pytest.raises(FileExistsError):
        desktop.keep_export(item(BLOB, "CV-v1.pdf", b"changed"))
    assert first.read_bytes() == b"synthetic"
