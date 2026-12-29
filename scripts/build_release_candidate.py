"""Build a private, hash-manifested portfolio archive. Never publishes or stages Git."""

import argparse
import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE = {"private", ".git", ".venv", "__pycache__", "node_modules"}


def publication_paths():
    """Only reviewed repository-relative paths may enter an export."""
    path = ROOT / "config/publication_allowlist.json"
    names = json.loads(path.read_text("utf-8"))
    if not isinstance(names, list) or any(not isinstance(n, str) for n in names):
        raise ValueError("invalid_publication_allowlist")
    if len(names) != len(set(names)):
        raise ValueError("duplicate_publication_path")
    for name in names:
        rel = Path(name)
        if (
            rel.is_absolute()
            or ".." in rel.parts
            or any(p in EXCLUDE for p in rel.parts)
            or "\\" in name
            or ":" in name
            or name == "MASTER_PROMPT.md"
            or name == "RELEASE_MANIFEST.json"
            or rel.name == ".env"
            or (rel.name.startswith(".env.") and rel.name != ".env.example")
        ):
            raise ValueError("private_or_unsafe_publication_path")
        target = ROOT / rel
        if target.is_symlink() or not target.resolve().is_relative_to(ROOT.resolve()):
            raise ValueError("unsafe_publication_target")
        if not target.is_file():
            raise ValueError("missing_publication_file")
    return names


def needles():
    values = []
    path = ROOT / "private/milestone2_readiness/product_inputs.json"
    if path.exists():
        candidate = json.loads(path.read_text("utf-8"))["profile"]["candidate"]
        for key in ("full_name", "contact_email", "phone", "phone_number"):
            val = candidate.get(key, {}).get("value")
            if isinstance(val, str) and len(val) > 5:
                values.extend([val.casefold(), val.replace(" ", "-").casefold()])
    return values


def scan(raw, personal):
    text = raw.decode("utf-8", errors="replace").casefold()
    return any(v in text for v in personal) or bool(
        re.search(
            r"gocspx-[a-z0-9_-]{15,}|sk-proj-[a-z0-9_-]{30,}|"
            r"gsk_[a-z0-9]{20,}|gh[pousr]_[a-z0-9]{25,}|github_pat_[a-z0-9_]{30,}|"
            r"ya29\.[a-z0-9_-]{20,}|"
            r"-----begin (?:rsa |ec |openssh )?private key-----",
            text,
        )
    )


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-only", action="store_true")
    parser.add_argument("--version", help="Version label such as 1.0.0; no publication implied")
    parser.add_argument(
        "--repository", action="store_true", help="Extract a new clean private tree"
    )
    args = parser.parse_args()
    if args.version and not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        parser.error("version must have three numeric components")
    if args.repository and (not args.version or args.audit_only):
        parser.error("repository extraction requires a versioned non-audit build")
    return args


def audit_objects(objects):
    """Scan all history and unreachable objects, with bounded Git subprocess overhead."""
    pending = []
    total = 0
    for line in objects:
        oid, kind, size = line.split()
        if kind == "tree":
            continue
        if kind not in {"blob", "tag", "commit"} or not size.isdecimal():
            raise ValueError("unexpected_git_object")
        if pending and (len(pending) >= 128 or total + int(size) > 4 * 1024 * 1024):
            yield from _read_objects(pending)
            pending = []
            total = 0
        pending.append((oid, kind, int(size)))
        total += int(size)
    if pending:
        yield from _read_objects(pending)


def _read_objects(batch):
    ids = "".join(oid + "\n" for oid, _, _ in batch)
    output = subprocess.run(
        ["git", "cat-file", "--batch"],
        cwd=ROOT,
        input=ids.encode("ascii"),
        check=True,
        capture_output=True,
    ).stdout
    cursor = 0
    for oid, kind, length in batch:
        header = f"{oid} {kind} {length}\n".encode("ascii")
        start = cursor + len(header)
        end = start + length
        if not output.startswith(header, cursor) or output[end : end + 1] != b"\n":
            raise ValueError("git_object_read_failed")
        yield oid, output[start:end]
        cursor = end + 1
    if cursor != len(output):
        raise ValueError("unexpected_git_output")


def main():
    args = arguments()
    personal = needles()
    out = ROOT / "private/portfolio_release"
    out.mkdir(parents=True, exist_ok=True)
    objects = subprocess.run(
        [
            "git",
            "cat-file",
            "--batch-all-objects",
            "--batch-check=%(objectname) %(objecttype) %(objectsize)",
        ],
        cwd=ROOT,
        capture_output=True,
        check=True,
        text=True,
    ).stdout.splitlines()
    findings, checked = [], 0
    for oid, raw in audit_objects(objects):
        checked += 1
        if scan(raw, personal):
            findings.append({"kind": "git_object", "id": oid})
    files = {}
    for name in publication_paths():
        raw = (ROOT / name).read_bytes()
        if scan(raw, personal):
            findings.append({"kind": "release_file", "path": name})
        files[name] = raw
    # Include linked public Markdown so the handover does not ship broken local docs.
    # Private references are never followed, even when a public report mentions one.
    pending = [name for name in files if name.endswith(".md")]
    seen, missing = set(), set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        for target in re.findall(r"\]\(([^)]+)\)", files[name].decode("utf-8", errors="replace")):
            u = urlsplit(target.strip("<>"))
            if u.scheme or u.netloc or not u.path or u.path.startswith("/"):
                continue
            path = (ROOT / name).parent / unquote(u.path)
            path = path.resolve()
            if not path.is_relative_to(ROOT) or path.suffix != ".md":
                continue
            rel = path.relative_to(ROOT)
            if any(part in EXCLUDE for part in rel.parts):
                continue
            key = rel.as_posix()
            if key in files:
                continue
            # Links never expand the reviewed publication boundary.
            missing.add(key)
    report = {
        "git_objects_checked": checked,
        "git_objects_total": len(objects),
        "release_files": len(files),
        "findings": findings,
        "published": False,
        "missing_linked_documents": sorted(missing),
        "images": "No screenshots approved in this checkpoint",
        "version": args.version,
        "audit_only": args.audit_only,
        "git_history_empty": not objects,
    }
    audit = out / (f"audit-v{args.version}.json" if args.version else "audit.json")
    audit.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if findings or missing:
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "findings": len(findings),
                    "missing_linked_documents": len(missing),
                    "report": audit.relative_to(ROOT).as_posix(),
                }
            )
        )
        return 1
    if args.audit_only:
        print(json.dumps(report))
        return 0
    manifest = {name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(files.items())}
    stem = f"CareerPilot-v{args.version}" if args.version else "CareerPilot-release-candidate"
    repository = out / stem
    if args.repository and repository.exists():
        raise SystemExit("Clean repository path already exists; preserve it and review explicitly.")
    archive = out / (stem + ".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for name, raw in files.items():
            z.writestr(name, raw)
        z.writestr("RELEASE_MANIFEST.json", json.dumps(manifest, indent=2))
    if args.repository:
        repository.mkdir()
        # Source paths were selected relative to ROOT. Enforce containment again at extraction.
        for name, raw in files.items():
            target = repository / name
            if not target.resolve().is_relative_to(repository.resolve()):
                raise ValueError("release_path_outside_repository")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        (repository / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest, indent=2))
        report["repository"] = repository.relative_to(ROOT).as_posix()
    report.update(
        archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
        bytes=archive.stat().st_size,
    )
    audit.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "findings"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
