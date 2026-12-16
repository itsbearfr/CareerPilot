"""Google Sheets values protocol exercised exclusively through an in-memory transport.

No credentials or real spreadsheet IDs are accepted. Mock locking is NOT a claim that
Google Sheets offers compare-and-swap or distributed locks.
"""

import json
import re
import threading
from urllib.parse import unquote

import httpx

from app.applications.domain import ApplicationError, digest, require_sandbox

QUEUE_HEADERS = [
    "application_id",
    "version",
    "owner",
    "status",
    "company",
    "title",
    "application_url",
    "package_hash",
    "next_action",
    "updated_at",
    "attempt_id",
    "lease_until",
    "mode",
    "payload_json",
    "checksum",
]
EVENT_HEADERS = ["event_id", "application_id", "command_json"]


class MockSheetsTransport(httpx.MockTransport):
    def __init__(self):
        self.tabs = {"Queue": [QUEUE_HEADERS.copy()], "Events": [EVENT_HEADERS.copy()]}
        self.lock = threading.RLock()
        self.requests = []
        self.fail_before_write = False
        self.lose_ack = False
        super().__init__(self.handle)

    def handle(self, request):
        with self.lock:
            self.requests.append((request.method, str(request.url)))
            prefix = "/v4/spreadsheets/sandbox-sheet/values"
            if request.url.host != "sheets.googleapis.com" or not request.url.path.startswith(
                prefix
            ):
                return httpx.Response(403)
            if request.method == "GET":
                tab = unquote(request.url.path.split("/values/", 1)[1]).split("!", 1)[0]
                if tab not in self.tabs:
                    return httpx.Response(404)
                return httpx.Response(
                    200, json={"values": self.tabs[tab], "majorDimension": "ROWS"}
                )
            if request.method == "POST" and request.url.path.endswith("values:batchUpdate"):
                if self.fail_before_write:
                    self.fail_before_write = False
                    return httpx.Response(503)
                body = json.loads(request.content)
                if body.get("valueInputOption") != "RAW":
                    return httpx.Response(400)
                for update in body["data"]:
                    target = re.fullmatch(
                        r"(Queue|Events)!A([2-9][0-9]*|1[0-9]+):[A-Z]+[0-9]+", update["range"]
                    )
                    if target is None:
                        return httpx.Response(400)
                    tab, row = target[1], int(target[2]) - 1
                    while len(self.tabs[tab]) <= row:
                        self.tabs[tab].append([])
                    self.tabs[tab][row] = update["values"][0]
                if self.lose_ack:
                    self.lose_ack = False
                    raise httpx.ReadTimeout("simulated_lost_ack")
                return httpx.Response(200, json={"spreadsheetId": "sandbox-sheet"})
            return httpx.Response(405)


class SheetsQueueAdapter:
    def __init__(
        self, transport: MockSheetsTransport, mode="sandbox", spreadsheet_id="sandbox-sheet"
    ):
        require_sandbox(mode)
        if type(transport) is not MockSheetsTransport or spreadsheet_id != "sandbox-sheet":
            raise ApplicationError("mock_sheets_transport_required")
        self.transport = transport
        self.client = httpx.Client(
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            timeout=10,
            base_url="https://sheets.googleapis.com/v4/spreadsheets/sandbox-sheet/",
        )

    def close(self):
        self.client.close()

    def read(self, tab):
        if tab not in {"Queue", "Events"}:
            raise ApplicationError("sandbox_tab_required")
        try:
            response = self.client.get("values/" + tab + "!A1:O1001")
            response.raise_for_status()
            rows = response.json()["values"]
            headers = QUEUE_HEADERS if tab == "Queue" else EVENT_HEADERS
            if len(rows) > 1001 or not rows or rows[0] != headers:
                raise ValueError()
            if any(len(row) != len(headers) for row in rows[1:]):
                raise ValueError()
            return rows
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise ApplicationError("sheet_read_failed") from None

    def write_row(self, tab, row_number, values):
        if row_number > 1001:
            raise ApplicationError("sandbox_sheet_capacity")
        try:
            response = self.client.post(
                "https://sheets.googleapis.com/v4/spreadsheets/sandbox-sheet/values:batchUpdate",
                json={
                    "valueInputOption": "RAW",
                    "data": [
                        {
                            "range": f"{tab}!A{row_number}:O{row_number}",
                            "majorDimension": "ROWS",
                            "values": [values],
                        }
                    ],
                },
            )
            response.raise_for_status()
        except httpx.HTTPError:
            raise ApplicationError("sheet_write_unconfirmed") from None

    def publish(self, payload, known_versions):
        with self.transport.lock:
            rows = self.read("Queue")
            matches = [
                (i, row) for i, row in enumerate(rows[1:], 2) if row[0] == payload["application_id"]
            ]
            if len(matches) > 1:
                raise ApplicationError("duplicate_sheet_identity")
            row_number = len(rows) + 1
            if matches:
                row_number, row = matches[0]
                try:
                    remote = json.loads(row[-2])
                    version = int(row[1])
                    expected_row = self.queue_row(remote)
                    if row != expected_row or remote != known_versions.get(version):
                        raise ValueError()
                except (ValueError, TypeError, KeyError):
                    raise ApplicationError("sheet_version_or_content_conflict") from None
                if version >= payload["version"]:
                    return  # Already delivered (including a lost acknowledgement); never regress.
            self.write_row("Queue", row_number, self.queue_row(payload))
            readback = self.read("Queue")
            if readback[row_number - 1] != self.queue_row(payload):
                raise ApplicationError("sheet_readback_conflict")

    @staticmethod
    def queue_row(payload):
        cells = [
            payload.get(k, "") if payload.get(k) is not None else "" for k in QUEUE_HEADERS[:-2]
        ]
        return cells + [json.dumps(payload, sort_keys=True), digest(payload)]

    def append_event(self, application_id, command):
        # Simulator writes actor events, never CareerPilot-owned Queue cells.
        with self.transport.lock:
            rows = self.read("Events")
            self.write_row(
                "Events",
                len(rows) + 1,
                [command["event_id"], application_id, json.dumps(command, sort_keys=True)],
            )

    def events(self):
        rows = self.read("Events")
        result = []
        for row in rows[1:]:
            try:
                command = json.loads(row[2])
                if command["event_id"] != row[0]:
                    raise ValueError()
                result.append((row[1], command))
            except (ValueError, TypeError, KeyError):
                raise ApplicationError("invalid_sheet_event") from None
        return result
