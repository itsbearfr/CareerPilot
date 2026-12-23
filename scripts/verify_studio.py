"""Synthetic student format verification with explicit content controls."""

import io
from zipfile import ZipFile


def example(long=False):
    lines = [
        ("name", "Zoë Peña"),
        ("line", "zoe@example.invalid"),
        ("line", "https://example.invalid/portfolio/study?ref=cpp&year=2026#work"),
        ("heading", "Education"),
        ("line", "BSc Computer Science · Expected 2028"),
        ("heading", "Skills"),
        ("line", "C++ · C# · Python · SQL · FastAPI"),
        ("heading", "Projects"),
        ("project", "Document processing · Team prototype"),
        (
            "bullet",
            "Implemented PDF text extraction and evaluated "
            "the team’s NLP summarizer on 100 held-out documents.",
        ),
        ("project", "Query console · Student project"),
        ("bullet", "Implemented FastAPI endpoints and PostgreSQL indexes."),
        (
            "bullet",
            "Median query time changed from 120 ms to 80 ms in a local "
            "benchmark on 10,000 synthetic records.",
        ),
        ("heading", "Achievements"),
        ("line", "Award of ₹1,000 · 50% grant · Café & science"),
        ("line", r"Literal syntax \input{never} \write18{never} # $ % & _ ^ ~"),
    ]
    if long:
        lines.extend(
            [
                ("heading", "Additional work"),
                ("project", "Data notebook · " + "Local observations " * 7),
                ("line", "https://example.invalid/" + "student-work-" * 12),
            ]
        )
        lines.extend(
            ("bullet", f"Exercise {i} · Reviewed document order for a local student prototype.")
            for i in range(1, 38)
        )
    return [dict(style=k, text=v.strip()) for k, v in lines]


def normalized(text):
    return "".join(text.split())


def verify(blocks, payload):
    from app.workbench.formats import LINK, font, layout
    from docx import Document
    from pypdf import PdfReader

    expected = "\n".join(b["text"] for b in blocks)
    wanted = set(LINK.findall(expected))
    assert payload["txt"].decode() == expected
    pdf = PdfReader(io.BytesIO(payload["pdf"]), strict=True)
    text = [p.extract_text() for p in pdf.pages]
    assert all(t.strip() for t in text)
    assert normalized("".join(text)) == normalized(expected)
    assert {a.get_object()["/A"]["/URI"] for p in pdf.pages for a in p.get("/Annots", [])} == wanted
    assert not pdf.metadata.author
    seen = {}
    for n, _, x, y, size, _run, length, _, _ in layout(blocks, font()[1]):
        assert 40 <= x < x + length <= 552 and 40 <= y < 800 and size >= 11
        if n in seen:
            prev, right = seen[n]
            assert (y == prev and x >= right - 0.01) or y + size < prev
        seen[n] = (y, x + length)
    doc = Document(io.BytesIO(payload["docx"]))
    assert [p.text for p in doc.paragraphs] == expected.splitlines()
    assert {r.target_ref for r in doc.part.rels.values() if r.is_external} == wanted
    assert not (
        doc.core_properties.author
        or doc.core_properties.comments
        or doc.core_properties.last_modified_by
    )
    with ZipFile(io.BytesIO(payload["docx"])) as package:
        assert not any("comments" in k or "vbaProject" in k for k in package.namelist())
        xml = package.read("word/document.xml")
        assert b"w:vanish" not in xml and b"w:instrText" not in xml
    tex = payload["tex"].decode()
    assert r"\input{never}" not in tex and r"\write18{never}" not in tex
    assert tex.count(r"\href{") == len(LINK.findall(expected))
    for raw in payload.values():
        assert not any(
            k in raw
            for k in (
                b"studioNotes",
                b"evidence-id",
                b"machine-path",
                b"rejected-text",
                b"private-token",
            )
        )
    return len(text)


def main():
    from benchmark_ingestion import initialize

    private = initialize()
    from app.workbench.formats import render
    from benchmark_ingestion import evidence_root

    folder = evidence_root(private, "v2-r8") / "documents"
    assert folder.resolve().parent.parent == private
    folder.mkdir(parents=True, exist_ok=True)
    for length in (False, True):
        label = "long" if length else "student"
        blocks = example(length)
        output = render(blocks)
        for kind, raw in output.items():
            (folder / (label + "." + kind)).write_bytes(raw)
        pages = verify(blocks, output)
        assert pages == 1 + int(length)
        try:
            verify(blocks, {**output, "pdf": render(blocks[:-1])["pdf"]})
        except AssertionError:
            pass
        else:
            raise AssertionError("content loss undetected")
        print(
            label, len(blocks), "blocks", pages, "pages, no missing content, damaged control caught"
        )


if __name__ == "__main__":
    main()
