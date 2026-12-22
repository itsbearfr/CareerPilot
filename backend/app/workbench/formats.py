"""Trusted renderers over one ordered sequence of employer-visible blocks."""

import io
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from fastapi import HTTPException

VERSION = "student-a4-v1"
LOCK = Lock()
LINK = re.compile(r"https://[^\s<>]+")
SIZES = {"name": 18, "heading": 14, "project": 12, "line": 11, "bullet": 11}


def verified(blocks):
    if not blocks or sum(len(b["text"]) for b in blocks) > 50000:
        raise HTTPException(422, "review_document_length")
    for block in blocks:
        value = block["text"]
        if (
            not value.strip()
            or block["style"] not in SIZES
            or any(unicodedata.category(c) in ("Cc", "Cf", "Cs") and c != "\n" for c in value)
        ):
            raise HTTPException(422, "unsupported_character")
        if re.search(
            r"(?i)(?:\b[a-z]:[\\/]|file://|/home/|/users/|bearer\s+\S+|"
            r"\b(?:[\w-]*token|secret|api_key|password|signature)=|\b[a-f0-9]{64}\b|"
            r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b)",
            value,
        ):
            raise HTTPException(422, "private_reference_in_document")
        for match in LINK.finditer(value):
            try:
                p = urlsplit(match[0])
                if (
                    not p.hostname
                    or p.username is not None
                    or p.port not in (None, 443)
                    or "\\" in match[0]
                ):
                    raise ValueError
            except ValueError:
                raise HTTPException(422, "invalid_public_link") from None
    return "\n".join(b["text"] for b in blocks)


def runs(text):
    pos = 0
    for match in LINK.finditer(text):
        if pos < match.start():
            yield text[pos : match.start()], False
        yield match[0], True
        pos = match.end()
    if pos < len(text):
        yield text[pos:], False


@lru_cache(maxsize=1)
def font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    pairs = [
        ("C:/Windows/Fonts/tahoma.ttf", "Tahoma"),
        ("C:/Windows/Fonts/arial.ttf", "Arial"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVu Sans"),
        ("Vera.ttf", "Bitstream Vera Sans"),
    ]
    filename, name = next(p for p in pairs if Path(p[0]).is_file() or p[0] == "Vera.ttf")
    face = TTFont("CareerStudio", filename)
    pdfmetrics.registerFont(face)
    return name, face


def layout(blocks, face):
    """Measure every line, splitting long unbroken tokens at glyph boundaries."""
    from reportlab.lib.pagesizes import A4

    width, height = A4
    margin = 45
    lines = []
    y = height - margin
    page = 1
    for i, block in enumerate(blocks):
        style = block["style"]
        size = SIZES[style]
        x0 = margin + (12 if style == "bullet" else 0)
        gap = 9 if style == "heading" else 5
        y -= gap
        leading = size * 1.36
        if style in ("heading", "project") and y < margin + 4 * leading:
            page += 1
            y = height - margin
        x = x0
        first = True
        for part, link in runs(block["text"]):
            for word in re.findall(r"[^\s]+|[^\S\n]+|\n", part):

                def measure(value, pts=size):
                    return face.stringWidth(value, pts)

                if word == "\n" or (x > x0 and x + measure(word) > width - margin):
                    y -= leading
                    x = x0
                    if word.isspace():
                        continue
                while word:
                    if y - leading < margin:
                        page += 1
                        x = x0
                        y = height - margin
                    count = len(word)
                    if x + measure(word) > width - margin:
                        low, high = 1, len(word)
                        while low < high:
                            mid = (low + high + 1) // 2
                            if x + measure(word[:mid]) > width - margin:
                                high = mid - 1
                            else:
                                low = mid
                        count = low
                    run, word = word[:count], word[count:]
                    length = measure(run)
                    lines.append(
                        (page, i, x, y - size, size, run, length, part if link else "", first)
                    )
                    first = False
                    x += length
                    if word:
                        y -= leading
                        x = x0
        y -= leading
    return lines


def pdf(blocks):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas

    buf = io.BytesIO()
    with LOCK:
        _, face = font()
        if any(ord(c) not in face.face.charWidths for c in verified(blocks) if c != "\n"):
            raise HTTPException(422, "unsupported_pdf_glyph")
        canvas = Canvas(buf, pagesize=A4, invariant=1, pageCompression=1)
        canvas.setTitle("Résumé")
        canvas.setAuthor("")
        canvas.setCreator("")
        page = 1
        current = None
        text = ""

        def flush():
            if current:
                x, y, size, url = current
                canvas.setFillColorRGB(
                    *((0.04, 0.29, 0.40) if url or size > 11 else (0.09, 0.15, 0.21))
                )
                canvas.setFont("CareerStudio", size)
                canvas.drawString(x, y, text)
                if url:
                    canvas.linkURL(
                        url, (x, y - 2, x + face.stringWidth(text, size), y + size), relative=0
                    )

        for n, _i, x, y, size, run, _, url, first in layout(blocks, face):
            if first or n != page or not current or current[1:] != (y, size, url):
                flush()
                if n != page:
                    canvas.showPage()
                    page = n
                current = (x, y, size, url)
                text = ""
            text += run
        flush()
        canvas.save()
    return buf.getvalue()


def docx(blocks):
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor
    from docx.text.run import Run

    doc = Document()
    props = doc.core_properties
    props.author = props.last_modified_by = props.comments = props.keywords = props.subject = ""
    props.title = "Résumé"
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Mm(16)
    for style, size in SIZES.items():
        spec = doc.styles.add_style("Resume " + style, WD_STYLE_TYPE.PARAGRAPH)
        spec.base_style = doc.styles[
            {"heading": "Heading 1", "project": "Heading 2"}.get(style, "Normal")
        ]
        spec.font.size = Pt(size)
        spec.font.name = font()[0]
        spec.font.bold = size > 11
        spec.font.color.rgb = RGBColor.from_string("11475B" if size > 11 else "182735")
        pf = spec.paragraph_format
        pf.space_before = Pt(5)
        pf.space_after = Pt(1)
        pf.line_spacing = 1.2
        pf.keep_with_next = size > 11
        if style == "bullet":
            pf.left_indent = Pt(12)
    for b in blocks:
        p = doc.add_paragraph(style="Resume " + b["style"])
        for value, link in runs(b["text"]):
            if not link:
                p.add_run(value)
                continue
            anchor = OxmlElement("w:hyperlink")
            anchor.set(qn("r:id"), p.part.relate_to(value, RT.HYPERLINK, is_external=True))
            el = OxmlElement("w:r")
            anchor.append(el)
            p._p.append(anchor)
            run = Run(el, p)
            run.text = value
            run.underline = True
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def escaped(value):
    special = {c: "\\" + c for c in "#$%&_{}"}
    special.update(
        {
            "\\": r"\textbackslash{}",
            "^": r"\textasciicircum{}",
            "~": r"\textasciitilde{}",
            "\n": r"\newline{}",
        }
    )
    return "".join(special.get(c, c) for c in value)


def latex(blocks):
    body = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage{fontspec}",
        r"\XeTeXgenerateactualtext=1",
        r"\setmainfont{" + font()[0] + "}",
        r"\setlength{\oddsidemargin}{-9mm}\setlength{\textwidth}{178mm}",
        r"\setlength{\topmargin}{-9mm}\setlength{\textheight}{264mm}",
        r"\setlength{\headheight}{0pt}\setlength{\headsep}{0pt}",
        r"\newcommand{\href}[2]{\special{pdf:bann << /Subtype /Link /Border [0 0 0] "
        r"/A << /S /URI /URI <#1> >> >>}#2\special{pdf:eann}}",
        r"\pagestyle{empty}",
        r"\setlength{\parindent}{0pt}",
        r"\setlength{\parskip}{5pt}",
        r"\begin{document}",
        r"\raggedright\hyphenpenalty=10000",
    ]
    for b in blocks:
        line = ""
        for value, link in runs(b["text"]):
            if link:
                # XeTeX's PDF driver accepts a hexadecimal string as a URI.
                dest = value.encode("utf8").hex()
                label = r"\allowbreak{}".join(escaped(c) for c in value)
                line += r"\href{" + dest + "}{" + label + "}"
            else:
                line += escaped(value)
        size = SIZES[b["style"]]
        body.append(
            r"{\fontsize{" + str(size) + "}{" + str(size + 4) + r"}\selectfont " + line + r"\par}"
        )
    return ("\n".join([*body, r"\end{document}", ""])).encode()


def render(blocks):
    text = verified(blocks)
    return dict(pdf=pdf(blocks), docx=docx(blocks), tex=latex(blocks), txt=text.encode())
