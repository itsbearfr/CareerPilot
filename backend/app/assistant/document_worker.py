"""Bounded child process for PDF/DOCX extraction; never execute document code."""

import json
import sys

from app.assistant.documents import extract


def main():
    raw = sys.stdin.buffer.read(16 * 1024 * 1024 + 1)
    try:
        from pypdf import apply_configuration

        with apply_configuration(
            zlib_maximum_output_length=8_000_000, maximum_declared_stream_length=8_000_000
        ):
            result = extract(
                raw, "upload" + sys.argv[1], 16 * 1024 * 1024, detailed=sys.argv[2:] == ["spans"]
            )
    except Exception:
        # Parser error strings can include document contents; never log them.
        result = {"error": "document_unreadable_or_unsafe"}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=True).encode("utf-8"))


if __name__ == "__main__":
    main()
