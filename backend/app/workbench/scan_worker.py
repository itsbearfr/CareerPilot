"""Decode only the scanned page. Input and output use anonymous pipes."""

import struct
import sys

from app.assistant.documents import MAX_UPLOAD
from app.workbench.scan import decode

if __name__ == "__main__":
    try:
        w, h, data = decode(sys.stdin.buffer.read(MAX_UPLOAD + 1))
        sys.stdout.buffer.write(struct.pack(">II", w, h) + data)
    except ValueError:
        raise SystemExit(2) from None
