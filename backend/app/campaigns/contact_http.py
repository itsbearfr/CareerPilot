"""One public pinned GET; expose permanent redirects without following them."""

import socket
import threading
import time
from urllib.parse import urlsplit

from app.browser.inspection import AGENT, PinnedHTTPS, need, public_addresses


class CanonicalRedirect(ValueError):
    def __init__(self, location):
        super().__init__("canonical_redirect")
        self.location = location


def fetch(url, timeout):
    start = time.monotonic()
    p = urlsplit(url)
    need(p.scheme == "https" and not p.username and not p.password, "https_required")
    address = public_addresses(p.hostname, min(5, timeout))[0]
    remaining = timeout - (time.monotonic() - start)
    need(remaining > 0, "request_deadline")
    conn = PinnedHTTPS(p.hostname, address, remaining)

    def close():
        if conn.sock:
            try:
                conn.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        conn.close()

    timer = threading.Timer(remaining, close)
    timer.daemon = True
    timer.start()
    try:
        conn.request(
            "GET",
            p.path or "/",
            headers={
                "User-Agent": AGENT,
                "Accept-Encoding": "identity",
                "Connection": "close",
                "Accept": "text/plain" if p.path == "/robots.txt" else "text/html",
            },
        )
        response = conn.getresponse()
        if response.status in {301, 308}:
            raise CanonicalRedirect(response.getheader("Location", ""))
        need(response.status == 200, "http_" + str(response.status))
        need(response.getheader("Content-Encoding", "identity") == "identity", "encoded_body")
        length = response.getheader("Content-Length")
        need(length is None or (length.isdigit() and int(length) <= 2_097_152), "response_size")
        kind = response.getheader("Content-Type", "").split(";")[0].lower()
        need(
            kind == ("text/plain" if p.path == "/robots.txt" else "text/html"),
            "unsupported_content_type",
        )
        body = bytearray()
        while True:
            need(time.monotonic() - start < timeout, "request_deadline")
            block = response.read1(min(65536, 2_097_153 - len(body)))
            if not block:
                break
            body.extend(block)
            need(len(body) <= 2_097_152, "response_size")
        return bytes(body), kind
    finally:
        timer.cancel()
        close()
