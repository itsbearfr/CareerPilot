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
TEXT = {
    ".py",
    ".md",
    ".js",
    ".cjs",
    ".css",
    ".html",
    ".json",
    ".sql",
    ".toml",
    ".ini",
    ".yml",
    ".yaml",
    ".txt",
    ".lock",
    ".mako",
}
DOCS = {
    "AI_EVALUATION.md",
    "CONTINUOUS_OPERATION.md",
    "PORTFOLIO_HANDOVER.md",
    "PRODUCT_RUNBOOK.md",
    "COMPLETION_20261209.md",
    "RUNTIME_RESUME_20261209.md",
    "INTERVIEW_GUIDE.md",
    "PRODUCT_COMPLETION.md",
    "CAMPAIGN_RUNTIME_RESUME.md",
    "AUTOMATION_OPERATION_20261210.md",
    "AUTOMATION_OBJECTIVES.md",
    "HOSTED_OPERATION_READINESS.md",
    "V1_RELEASE.md",
    "V1_OPERATIONAL_HANDOVER.md",
    "DEMO_VIDEO_SCRIPT.md",
    "intelligence_evaluation.json",
}
ROOT_FILES = {
    "README.md",
    "ARCHITECTURE.md",
    "PROJECT_SPEC.md",
    "PROGRESS.md",
    "ROADMAP.md",
    "pyproject.toml",
    "uv.lock",
    "requirements.lock",
    "requirements-intelligence.lock",
    "Dockerfile",
    "Dockerfile.product",
    "Dockerfile.hosted",
    ".dockerignore",
    ".gitignore",
    ".env.example",
    "docker-compose.yml",
    "docker-compose.review.yml",
    "Dockerfile.review",
    "alembic.ini",
    "browser_alembic.ini",
    "pilot_alembic.ini",
    "outreach_alembic.ini",
}
EXCLUDE = {
    "private",
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    ".uv-cache",
}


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


def main():
    args = arguments()
    personal = needles()
    out = ROOT / "private/portfolio_release"
    out.mkdir(exist_ok=True)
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
    for line in objects:
        oid, kind, size = line.split()
        if kind not in {"blob", "commit", "tag"}:
            continue
        raw = subprocess.run(
            ["git", "cat-file", kind, oid], cwd=ROOT, capture_output=True, check=True
        ).stdout
        checked += 1
        if scan(raw, personal):
            findings.append({"kind": "git_object", "id": oid})
    files = {}
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT)
        if not path.is_file() or path.is_symlink() or any(p in EXCLUDE for p in rel.parts):
            continue
        allowed = (
            len(rel.parts) == 1
            and path.name in ROOT_FILES
            or rel.parts[0] in {"backend", "config", "scripts", "workflows", "evaluation"}
            and path.suffix in TEXT
            or rel.parts[0] == "docs"
            and (
                path.name in DOCS
                or path.name
                in {"product_complete_home_desktop.png", "product_complete_home_mobile.png"}
            )
        )
        if not allowed:
            continue
        raw = path.read_bytes()
        if scan(raw, personal):
            findings.append({"kind": "release_file", "path": rel.as_posix()})
        files[rel.as_posix()] = raw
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
            if not path.is_file():
                missing.add(key)
                continue
            raw = path.read_bytes()
            if scan(raw, personal):
                findings.append({"kind": "linked_document", "path": key})
            files[key] = raw
            pending.append(key)
    report = {
        "git_objects_checked": checked,
        "git_objects_total": len(objects),
        "release_files": len(files),
        "findings": findings,
        "published": False,
        "missing_linked_documents": sorted(missing),
        "images": "Sanitized home demonstration screenshots; not current runtime evidence",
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
