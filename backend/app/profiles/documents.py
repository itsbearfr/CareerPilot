"""Local, deterministic CV proposals. Wording is evidence of text, never of approval."""

import re
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import ValidationError

from app.assistant import documents
from app.profiles.schemas import Claim, Project
from app.profiles.store import SINGLE, Conflict, active, fact, normalized

SECTIONS = {
    "education": "education",
    "experience": "experience",
    "certifications": "certification",
    "achievements": "achievement",
    "projects": "project",
    "skills": "skill",
}


def proposals(extraction, key, existing):
    items = []
    seen = {(f.kind, f.normalized) for f in existing if active(f) or f.status == "proposed"}

    def add(kind, value, quote, locator, **extra):
        value = value.strip(" \t•·-")
        if not value or (kind, normalized(value)) in seen or len(items) >= 100:
            return
        try:
            claim = Claim(kind=kind, value=value, **extra)
        except ValidationError:
            return
        old = next(
            (f.id for f in existing if active(f) and f.kind == kind and kind in SINGLE), None
        )
        items.append(
            fact(
                claim, "extracted", reference=f"{key} · {locator}", quote=quote[:1500], replaces=old
            )
        )
        seen.add((kind, normalized(value)))

    group = None
    links = list(extraction.get("links", []))
    first = True
    for page in extraction["pages"]:
        ref = page["reference"]
        for raw in page["text"].splitlines():
            line = raw.strip()
            if not line:
                continue
            links.extend(re.findall(r"https://[^\s<>]+", line))
            name = re.match(r"(?i)^(?:full )?name\s*:\s*(.+)$", line)
            if name or (
                first
                and re.fullmatch(r"[^\W\d_][^\W\d_'-]+(?:[ '-][^\W\d_]+){1,4}", line)
                and line.lower() not in {"curriculum vitae", "technical skills", "work experience"}
            ):
                add("full_name", name[1] if name else line, line, ref)
                first = False
                continue
            first = False
            heading = re.fullmatch(
                r"(?i)(?:technical |work |professional )?(education|experience|certifications|"
                r"achievements|projects|skills)(?:\s*:\s*(.*))?",
                line,
            )
            if heading:
                group = SECTIONS[heading[1].lower()]
                if not heading[2]:
                    continue
                line = heading[2]
            if re.match(r"(?i)^(?:portfolio|github|contact|links|references|interests)\b", line):
                group = None
            if line.startswith("https://"):
                continue
            if group == "skill":
                for skill in re.split(r"[,;|•]", line):
                    if len(skill.split()) <= 6:
                        add(group, skill, raw, ref)
            elif group == "project":
                parts = re.split(r"\s+[-–—|]\s+|:\s+", line, maxsplit=1)
                if len(parts[0]) <= 160 and len(line) <= 1500:
                    add(
                        group,
                        parts[0],
                        raw,
                        ref,
                        project=Project(description=line, supporting_evidence=line),
                    )
            elif group:
                add(group, line, raw, ref)
            if group == "education" or re.search(r"(?i)graduat|class of|expected", line):
                years = re.findall(r"\b20[0-9]{2}\b", line)
                if years and (len(years) == 1 or re.search(r"(?i)graduat|class of|expected", line)):
                    add("graduation_year", years[-1], raw, ref)
    for url in links:
        url = url.rstrip(".,;)")
        try:
            kind = "github" if urlsplit(url).hostname == "github.com" else "portfolio"
        except ValueError:
            continue
        add(kind, url, url, "document link")
    return items


def upload(profiles, workspace, body, raw, filename):
    suffix = Path(filename).suffix.lower()
    safe = "resume" + suffix
    try:
        parsed = documents.extract_bounded(raw, safe, workspace.upload_limit)
    except ValueError:
        raise Conflict("invalid_or_unsafe_resume") from None
    if parsed["extraction_status"] != "readable":
        raise Conflict("resume_text_required")
    key = documents.sha(raw)

    def record(session, view):
        try:
            if any(r.sha256 == key for r in view.resumes):
                documents.write_original(workspace.root, raw, safe)
                return key, []
            row = workspace.register_document(raw, safe, "cv", parsed, session=session)
        except ValueError:
            raise Conflict("resume_registry_or_integrity_error") from None
        if row.get("sha256") != key or row.get("id") != key or row.get("kind") != "cv":
            raise Conflict("document_identity_conflict")
        return key, proposals(parsed, key, view.facts)

    return profiles.change(body, upload=record)
