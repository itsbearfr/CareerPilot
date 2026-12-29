"""A public export must not copy operator files or silently ship broken documentation."""

import hashlib
import importlib.util
import json
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_release_candidate.py"


@pytest.fixture
def release(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("portfolio_release_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=""))
    (tmp_path / "private").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/publication_allowlist.json").write_text(
        json.dumps(["README.md", ".env.example"])
    )
    (tmp_path / "README.md").write_text("# Synthetic release\n")
    (tmp_path / ".env").write_text("PRIVATE_OPERATOR_VALUE=must-not-export")
    (tmp_path / ".env.example").write_text("EXAMPLE=configure-locally")
    (tmp_path / "private/personal.pdf").write_bytes(b"synthetic private asset")
    return module


def test_audit_only_does_not_build_or_export_private_files(release, monkeypatch):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--audit-only", "--version", "1.0.0"])
    assert release.main() == 0
    out = release.ROOT / "private/portfolio_release"
    report = json.loads((out / "audit-v1.0.0.json").read_text())
    assert report["release_files"] == 2 and report["git_history_empty"]
    assert report["findings"] == [] and report["audit_only"]
    assert not list(out.glob("*.zip"))


def test_versioned_archive_and_clean_tree_preserve_hashes(release, monkeypatch):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--version", "1.0.0", "--repository"])
    assert release.main() == 0
    out = release.ROOT / "private/portfolio_release"
    tree = out / "CareerPilot-v1.0.0"
    with zipfile.ZipFile(out / "CareerPilot-v1.0.0.zip") as archive:
        assert archive.testzip() is None
        manifest = json.loads(archive.read("RELEASE_MANIFEST.json"))
        assert set(manifest) == {"README.md", ".env.example"}
        for name, fingerprint in manifest.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == fingerprint
            assert (tree / name).read_bytes() == archive.read(name)
    assert not (tree / ".git").exists() and not (tree / ".env").exists()
    # A repeated build must not replace an already reviewed source tree.
    with pytest.raises(SystemExit, match="already exists"):
        release.main()


def test_missing_public_document_blocks_export(release, monkeypatch):
    (release.ROOT / "README.md").write_text("[Missing](docs/missing.md)")
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--version", "1.0.0"])
    assert release.main() == 1
    assert not (release.ROOT / "private/portfolio_release/CareerPilot-v1.0.0.zip").exists()


@pytest.mark.parametrize("version", ["../../private", "1.0.0/../../x", "1.0", "v1.0.0"])
def test_version_cannot_be_a_path(release, monkeypatch, version):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--version", version])
    with pytest.raises(SystemExit):
        release.arguments()


@pytest.mark.parametrize(
    "name",
    [
        "../outside",
        "private/file.json",
        "MASTER_PROMPT.md",
        ".env",
        ".env.local",
        "C:/secret",
        "private\\file.json",
    ],
)
def test_publication_boundary_rejects_private_paths(release, name):
    (release.ROOT / "config/publication_allowlist.json").write_text(json.dumps([name]))
    with pytest.raises(ValueError):
        release.publication_paths()


def test_existing_unapproved_link_does_not_expand_export(release, monkeypatch):
    (release.ROOT / "README.md").write_text("[Operator](operator.md)")
    (release.ROOT / "operator.md").write_text("Local-only evidence")
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--audit-only"])
    assert release.main() == 1


def test_audit_preserves_binary_content_and_checks_batch_boundaries(release, monkeypatch):
    history = [
        (f"{n:040x}", ("blob", "commit", "tag")[n % 3], bytes([n, 0, 10])) for n in range(130)
    ]
    payloads = {oid: f"{oid} {kind} 3\n".encode() + data + b"\n" for oid, kind, data in history}
    sizes = []

    def batch(args, **kwargs):
        assert args == ["git", "cat-file", "--batch"] and kwargs["check"]
        ids = kwargs["input"].decode().splitlines()
        sizes.append(len(ids))
        return SimpleNamespace(stdout=b"".join(payloads[oid] for oid in ids))

    monkeypatch.setattr(release.subprocess, "run", batch)
    listing = [f"{oid} {kind} 3" for oid, kind, _ in history]
    assert list(release.audit_objects(listing)) == [(oid, data) for oid, _, data in history]
    assert sizes == [128, 2]


@pytest.mark.parametrize(
    "output", [b"", b"a missing\n", b"b blob 2\nhi\n", b"a blob 2\nh\n", b"a blob 2\nhi\nx"]
)
def test_audit_does_not_accept_missing_or_changed_objects(release, monkeypatch, output):
    monkeypatch.setattr(release.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=output))
    with pytest.raises(ValueError):
        list(release.audit_objects(["a blob 2"]))
