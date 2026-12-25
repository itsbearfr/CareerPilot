"""Check Word's fixed-layout output against the two synthetic Studio controls.

Run verify_studio_restore first. Open each newly generated, synthetic DOCX read-only
with macros and link updates disabled in Word. Compare the hyperlink, repaginate,
export to <preset>-word.pdf beside the originals and close without saving. Run
this script with the relative reviewed directory. No document is launched here.
"""

import re
import sys
from pathlib import Path

from pypdf import PdfReader


def verify(directory):
    if not re.fullmatch(r"private/eval-[0-9a-f]{10}/reviewed", directory):
        raise ValueError("synthetic_review_required")
    base = Path(__file__).resolve().parents[1] / directory
    assert base.resolve() == base
    seen = set()
    for name in ["ai", "backend"]:
        source = base / (name + ".txt")
        output = base / (name + "-word.pdf")
        assert all(p.resolve() == p and p.stat().st_size <= 2097152 for p in (source, output))
        expected = source.read_text(encoding="utf-8").split()
        assert ("indexing" in expected) == (name == "backend")
        seen.add(tuple(expected))
        document = PdfReader(output)
        assert "Word" in str(document.metadata.producer)
        assert len(document.pages) == 1
        page = document.pages[0]
        assert page.extract_text().split() == expected
        links = [a.get_object()["/A"]["/URI"] for a in page["/Annots"]]
        assert links == ["https://example.invalid/project/a"]
    assert len(seen) == 2
    print("Both Word pages match the distinct reviewed text and link target.")


if __name__ == "__main__":
    verify(sys.argv[1])
