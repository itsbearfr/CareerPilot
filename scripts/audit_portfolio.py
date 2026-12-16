"""Offline publication preflight. Reports locations, never credential or personal values."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {
    "private",
    ".git",
    ".venv",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    ".uv-cache",
    "node_modules",
}


def main():
    profile_path = ROOT / "private/milestone2_readiness/product_inputs.json"
    needles = []
    if profile_path.exists():
        profile = json.loads(profile_path.read_text("utf-8"))["profile"]["candidate"]
        for key in ("full_name", "contact_email"):
            value = profile.get(key, {}).get("value")
            if isinstance(value, str) and len(value) > 5:
                needles.append((key, value.casefold()))
                if key == "full_name":
                    needles.append(("personal_filename", value.replace(" ", "-").casefold()))
    findings = []
    scanned = 0
    for p in ROOT.rglob("*"):
        relative = p.relative_to(ROOT)
        if not p.is_file() or any(part in EXCLUDED for part in relative.parts):
            continue
        if p.name.startswith(".env") and p.name != ".env.example":
            continue
        if p.suffix not in {
            ".py",
            ".js",
            ".html",
            ".md",
            ".json",
            ".toml",
            ".yml",
            ".yaml",
            ".sql",
            ".txt",
        }:
            continue
        if p.stat().st_size > 4_000_000:
            continue
        content = p.read_text("utf-8", errors="replace")
        scanned += 1
        for number, line in enumerate(content.splitlines(), 1):
            for kind, needle in needles:
                if needle in line.casefold():
                    findings.append({"path": str(relative), "line": number, "kind": kind})
            if re.search(r"GOCSPX-[A-Za-z0-9_-]{15,}|sk-proj-[A-Za-z0-9_-]{30,}", line):
                findings.append(
                    {"path": str(relative), "line": number, "kind": "credential_pattern"}
                )
    private = ROOT / "private/portfolio_audit.json"
    private.write_text(
        json.dumps({"scanned_files": scanned, "findings": findings}, indent=2), "utf-8"
    )
    print(
        json.dumps(
            {
                "scanned_files": scanned,
                "findings": len(findings),
                "files_with_findings": len({f["path"] for f in findings}),
                "private_report": str(private.relative_to(ROOT)),
            }
        )
    )


if __name__ == "__main__":
    main()
