"""Bounded private document extraction and versioned, fact-preserving exports."""

import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.sax.saxutils import escape

MAX_UPLOAD = 8 * 1024 * 1024
MAX_TEXT = 120000


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def extract_bounded(raw, filename, limit=MAX_UPLOAD, *, detailed=False):
    """Untrusted parsing in a short-lived worker; no macros, OCR or network fetches."""
    if not 0 < len(raw) <= limit:
        raise ValueError("document_size_limit")
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise ValueError("pdf_or_docx_content_required")
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.assistant.document_worker",
                suffix,
                *(["spans"] if detailed else []),
            ],
            input=raw,
            capture_output=True,
            timeout=20,
            cwd=Path(__file__).resolve().parents[2],
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("document_extraction_timeout") from None
    if result.returncode or len(result.stdout) > 2_000_000:
        raise ValueError("document_unreadable_or_unsafe")
    value = json.loads(result.stdout)
    if "error" in value:
        raise ValueError(value["error"])
    return value


def extract(raw, filename, limit=MAX_UPLOAD, *, detailed=False):
    if not 0 < len(raw) <= limit:
        raise ValueError("document_size_limit")
    suffix = Path(filename).suffix.lower()
    pages, links, warnings, anchors = [], [], [], []
    if suffix == ".pdf" and raw.startswith(b"%PDF-"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw), strict=True)
        if reader.is_encrypted or len(reader.pages) > 30:
            raise ValueError("encrypted_or_too_many_pages")
        for i, page in enumerate(reader.pages):
            if len(page.get_contents().get_data() if page.get_contents() else b"") > 8_000_000:
                raise ValueError("pdf_page_content_limit")
            pages.append({"reference": f"page {i + 1}", "text": page.extract_text() or ""})
            if not pages[-1]["text"].strip():
                warnings.append(f"Page {i + 1} has no readable text")
            for annotation in page.get("/Annots", []):
                uri = annotation.get_object().get("/A", {}).get("/URI", "")
                if isinstance(uri, str) and uri.startswith("https://"):
                    links.append(uri)
                    anchors.append(dict(reference=f"page {i + 1} link", text=uri))
    elif suffix == ".docx" and raw.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if (
                len(entries) > 1000
                or sum(x.file_size for x in entries) > 30_000_000
                or any(x.flag_bits & 1 for x in entries)
                or any(
                    "vbaproject" in x.filename.lower() or "embeddings/" in x.filename.lower()
                    for x in entries
                )
                or "word/document.xml" not in archive.namelist()
            ):
                raise ValueError("unsafe_docx_container")
        from docx import Document

        doc = Document(io.BytesIO(raw))
        links.extend(
            r.target_ref
            for r in doc.part.rels.values()
            if r.reltype.endswith("/hyperlink") and r.target_ref.startswith("https://")
        )
        lines = [p.text for p in doc.paragraphs]
        lines.extend(" | ".join(c.text for c in r.cells) for t in doc.tables for r in t.rows)
        if detailed:
            from docx.text.paragraph import Paragraph

            p = t = 0
            for block in doc.iter_inner_content():
                if isinstance(block, Paragraph):
                    p += 1
                    pages.append(dict(reference=f"paragraph {p}", text=block.text))
                else:
                    t += 1
                    for index, row in enumerate(block.rows, 1):
                        pages.append(
                            dict(
                                reference=f"table {t} row {index}",
                                text=" | ".join(c.text for c in row.cells),
                            )
                        )
            anchors = [dict(reference=f"document link {i}", text=u) for i, u in enumerate(links, 1)]
            if doc.inline_shapes or any(
                r.reltype.endswith(("/header", "/footer", "/footnotes", "/endnotes"))
                for r in doc.part.rels.values()
            ):
                warnings.append("Images, headers, notes and footers may contain additional text")
        else:
            pages.append({"reference": "document paragraphs/tables", "text": "\n".join(lines)})
    else:
        raise ValueError("pdf_or_docx_content_required")
    text = "\n".join(p["text"] for p in pages)
    if len(text) > MAX_TEXT or (
        detailed and (len(pages) > 3000 or sum(len(x) for x in links) > MAX_TEXT)
    ):
        raise ValueError("document_text_limit")
    return {
        "text": text,
        "pages": pages,
        **({"warnings": warnings, "anchors": anchors} if detailed else {}),
        "extraction_status": "readable"
        if len(re.sub(r"\W", "", text)) >= 30
        else "unreadable_or_scanned",
        "ocr": "not_enabled",
        "sections": sections(text),
        "links": list(dict.fromkeys(links)),
    }


def sections(text):
    """Source-preserving interpretation, never approval or inferred employment."""
    names = {"education", "experience", "projects", "skills", "achievements", "certifications"}
    result = {"other": []}
    current = "other"
    for line in text.splitlines():
        clean = line.strip()
        if not clean:
            continue
        title = clean.casefold().strip(":")
        match = next((x for x in names if title == x or title == "technical " + x), None)
        if match:
            current = match
        else:
            result.setdefault(current, []).append(clean)
    return {
        "sections": result,
        "dates_and_metrics": sorted(set(re.findall(r"\b\d+(?:[.,]\d+)*(?:%|\+)?\b", text)))[:100],
        "interpretation": "Extracted source wording; section recognition can require review.",
    }


def comparison(new, base):
    def lines(text):
        return {re.sub(r"\s+", " ", x).strip() for x in text.splitlines() if x.strip()}

    flat_base, flat_new = re.sub(r"\s+", " ", base), re.sub(r"\s+", " ", new)
    added = {line for line in lines(new) if line not in flat_base}
    removed = {line for line in lines(base) if line not in flat_new}
    return {
        "unchanged_lines": len(lines(new) - added),
        "new_or_changed": sorted(added),
        "removed_or_reworded": sorted(removed),
        "requires_review": bool(added),
        "warning": "A text difference is a review candidate, not proof of a factual contradiction.",
    }


def write_original(root, raw, filename):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    key = sha(raw)
    suffix = Path(filename).suffix.lower()
    path = root / (key + suffix)
    if path.exists():
        if sha(path.read_bytes()) != key:
            raise ValueError("stored_document_integrity")
    else:
        with path.open("xb") as stream:
            stream.write(raw)
    return path.name


def exports(root, title, blocks, identity=None):
    """Same immutable approved text in PDF and DOCX; no evidence IDs in employer CV."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from pypdf import PdfReader
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer

    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    identity = identity or sha((title + repr(blocks)).encode())
    if not re.fullmatch(r"[a-f0-9]{64}", identity):
        raise ValueError("artifact_identity")
    pdf, docx = root / (identity + ".pdf"), root / (identity + ".docx")
    manifest = root / (identity + ".artifacts.json")
    if manifest.exists():
        cached = json.loads(manifest.read_text("utf-8"))
        if all(
            sha((root / cached[k]["file"]).read_bytes()) == cached[k]["sha256"]
            for k in ("pdf", "docx")
        ):
            return cached
        raise ValueError("generated_artifact_integrity_changed")
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = Inches(0.65)
    section.left_margin = section.right_margin = Inches(0.75)
    for name in ["Normal", "Title", "Heading 1", "Heading 2"]:
        doc.styles[name].font.name = "Times New Roman"
        doc.styles[name].font.size = Pt(11 if name == "Normal" else 13)
    doc.styles["Normal"].paragraph_format.space_after = Pt(4)

    def styled(paragraph, size=11, bold=False):
        paragraph.paragraph_format.space_before = Pt(7 if bold else 0)
        paragraph.paragraph_format.space_after = Pt(3)
        paragraph.paragraph_format.line_spacing = 1.05
        for run in paragraph.runs:
            run.font.name, run.font.size, run.font.bold = "Times New Roman", Pt(size), bold
            run.font.color.rgb = RGBColor(0, 0, 0)
        return paragraph

    styled(doc.add_paragraph(title), 16, True)
    normal = ParagraphStyle(
        "Body", fontName="Times-Roman", fontSize=11, leading=13.2, alignment=TA_LEFT, spaceAfter=5
    )
    heading = ParagraphStyle(
        "Heading",
        parent=normal,
        fontName="Times-Bold",
        fontSize=13,
        leading=15,
        spaceBefore=8,
        keepWithNext=True,
    )
    story = [Paragraph(escape(title), heading), Spacer(1, 6)]
    for name, lines in blocks:
        block_story = []
        if name:
            styled(doc.add_heading(name, 1), 12, True)
            block_story.append(Paragraph(escape(name), heading))
        for index, line in enumerate(lines):
            paragraph = doc.add_paragraph()
            from docx.opc.constants import RELATIONSHIP_TYPE
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn

            cursor = 0
            for match in re.finditer(r"https://[^\s<>]+", line):
                paragraph.add_run(line[cursor : match.start()])
                link = OxmlElement("w:hyperlink")
                link.set(
                    qn("r:id"),
                    paragraph.part.relate_to(
                        match.group(), RELATIONSHIP_TYPE.HYPERLINK, is_external=True
                    ),
                )
                run, element = OxmlElement("w:r"), OxmlElement("w:t")
                element.text = match.group()
                run.append(element)
                link.append(run)
                paragraph._p.append(link)
                cursor = match.end()
            paragraph.add_run(line[cursor:])
            styled(paragraph)
            if sum(map(len, lines)) < 1800:
                paragraph.paragraph_format.keep_with_next = index < len(lines) - 1
            safe = escape(line)
            for link in re.findall(r"https://[^\s<>]+", line):
                safe = safe.replace(
                    escape(link),
                    '<link href="'
                    + escape(link, {'"': "&quot;"})
                    + '">'
                    + escape(link)
                    + "</link>",
                )
            block_story.append(Paragraph(safe, normal))
        story.append(KeepTogether(block_story))
    doc.core_properties.author = ""
    doc.core_properties.created = datetime.now(UTC)
    doc.save(docx)
    SimpleDocTemplate(
        str(pdf), pagesize=letter, leftMargin=54, rightMargin=54, topMargin=47, bottomMargin=47
    ).build(story)
    read = PdfReader(pdf)
    pdf_text = " ".join(p.extract_text() or "" for p in read.pages)

    def normalize(s):
        return re.sub(r"\s+", "", s)

    if any(normalize(line) not in normalize(pdf_text) for _, lines in blocks for line in lines):
        raise ValueError("generated_pdf_text_mismatch")
    reopened = Document(docx)
    doc_text = "\n".join(p.text for p in reopened.paragraphs)
    if any(line not in doc_text for _, lines in blocks for line in lines):
        raise ValueError("generated_docx_text_mismatch")
    result = {
        "pdf": {"file": pdf.name, "sha256": sha(pdf.read_bytes())},
        "docx": {"file": docx.name, "sha256": sha(docx.read_bytes())},
        "pages": len(read.pages),
        "text_verified": True,
        "layout_review": "pending_visual_review",
        "links": re.findall(r"https://[^\s<>]+", doc_text),
    }
    manifest.write_text(json.dumps(result), "utf-8")
    return result
