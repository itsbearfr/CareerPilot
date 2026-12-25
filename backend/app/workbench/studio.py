"""Draft-only outputs. A saved selection never replaces an approved document."""

import base64
import io
from typing import Literal
from xml.sax.saxutils import escape

from fastapi import HTTPException
from pydantic import Field

from app.workbench.common import Revision, clock, confirmed, edit
from app.workbench.drafts import evidence, job_for
from app.workbench.planner import fingerprint
from app.workbench.ranking import tokens

TEMPLATES = {
    "backend": "api database backend server",
    "ml": "nlp model training evaluation",
    "ai": "retrieval agents language",
    "data": "sql analysis data pipeline",
}


def build(job, facts, template):
    target = set(
        tokens(
            job["title"]
            + " "
            + (job.get("description") or "")
            + " "
            + " ".join(job.get("required_skills") or [])
        )
    )
    preferred = set(tokens(TEMPLATES[template]))
    order = [
        "full_name",
        "contact_email",
        "portfolio",
        "github",
        "education",
        "graduation_year",
        "skill",
        "project",
        "experience",
        "achievement",
        "certification",
    ]
    rows = []
    for fact in facts:
        if fact.kind not in order:
            continue
        project = fact.project if fact.kind == "project" else None
        extra = []
        if project:
            extra = [
                project.description,
                project.responsibilities,
                project.contributions,
                ", ".join(project.technologies),
                *project.achievements,
                *project.metrics,
                *[str(link) for link in project.links],
                str(project.github or ""),
            ]
        line = " · ".join([fact.value, *filter(None, extra)])
        terms = set(tokens(line))
        overlap = sorted(target & terms)
        rows.append(
            dict(
                id=fact.id,
                kind=fact.kind,
                original=fact.value,
                text=line,
                source=fact.source,
                matched=overlap,
                score=len(overlap) * 3 + len(preferred & terms),
            )
        )
    return sorted(rows, key=lambda r: (order.index(r["kind"]), -r["score"], r["id"]))


def missing_evidence(job, facts):
    """Return required listing skills not established by confirmed facts (never inferred)."""
    from app.profiles.search import contains

    supported = " ".join(
        " ".join(
            filter(
                None,
                [
                    f.value,
                    *(
                        [
                            f.project.description,
                            f.project.contributions,
                            ", ".join(f.project.technologies),
                        ]
                        if f.kind == "project" and f.project
                        else []
                    ),
                ],
            )
        )
        for f in facts
        if f.kind in {"skill", "project", "experience", "certification"}
    )
    seen = set()
    missing = []
    for raw in job.get("required_skills") or []:
        term = str(raw).strip()
        key = term.casefold()
        if not term or key in seen:
            continue
        seen.add(key)
        if not contains(supported, [term]):
            missing.append(term)
    return missing


def render(lines, fmt):
    buf = io.BytesIO()
    if fmt == "docx":
        from docx import Document

        doc = Document()
        for text in lines:
            doc.add_paragraph(text)
        doc.save(buf)
    elif fmt == "pdf":
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import Paragraph, SimpleDocTemplate

        pdfmetrics.registerFont(TTFont("StudioVera", "Vera.ttf"))
        style = ParagraphStyle("Text", fontName="StudioVera", fontSize=11, leading=15, spaceAfter=8)
        if any(
            ord(c) not in pdfmetrics.getFont("StudioVera").face.charWidths
            for line in lines
            for c in line
            if not c.isspace()
        ):
            raise HTTPException(422, "unsupported_pdf_glyph_use_docx")
        SimpleDocTemplate(buf).build([Paragraph(escape(text), style) for text in lines])
    elif fmt == "tex":
        mapping = {c: "\\" + c for c in "#$%&_{}"}
        mapping.update(
            {"\\": r"\textbackslash{}", "^": r"\textasciicircum{}", "~": r"\textasciitilde{}"}
        )
        body = "\n\n".join("".join(mapping.get(c, c) for c in line) for line in lines)
        return (
            "\\documentclass{article}\n\\usepackage{fontspec}\n\\begin{document}\n\\sloppy\n"
            + body
            + "\n\\end{document}\n"
        ).encode()
    else:
        raise ValueError("unsupported_format")
    return buf.getvalue()


class Review(Revision):
    key: str
    template: Literal["backend", "ml", "ai", "data"]
    selection: list[str] = Field(default_factory=list, max_length=200)
    binding: str = ""
    action: Literal["preview", "save", "pdf", "docx", "tex"] = "preview"


def install(router, app):
    from app.dashboard.aurora_data import catalogue
    from app.workbench import exports, library, tailoring

    library.install(router, app)
    tailoring.install(router, app)
    exports.install(router, app)

    @router.post("/studio")
    def studio(body: Review):
        with edit(app, body.version) as (local, s, row):
            job = job_for(catalogue(app, row.data), body.key)
            view = app.state.profiles.read_in(s)
            facts = confirmed(view)
            rows = build(job, facts, body.template)
            base = evidence(view, row.data)
            stamp = fingerprint([job, base, rows, body.template])
            records = [r for r in local.get("studio", []) if r["key"] == body.key]
            if body.action == "preview":
                return dict(
                    rows=rows,
                    base=base,
                    binding=stamp,
                    versions=records,
                    requirements=job.get("required_skills") or [],
                    missing=missing_evidence(job, facts),
                )
            selected = [r for r in rows if r["id"] in body.selection]
            if stamp != body.binding or not selected or len(selected) != len(body.selection):
                raise HTTPException(409, "stale_or_unconfirmed_claims")
            if body.action == "save":
                record = dict(
                    key=body.key,
                    base=base,
                    binding=stamp,
                    template=body.template,
                    selection=body.selection,
                    at=clock().isoformat(),
                )
                local["studio"] = [record, *local.get("studio", [])][:50]
                return record
            lines = [r["kind"].replace("_", " ").title() + "  |  " + r["text"] for r in selected]
        return {"content": base64.b64encode(render(lines, body.action)).decode()}
