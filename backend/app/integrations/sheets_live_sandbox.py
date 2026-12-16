"""Real Sheets transport, restricted to an app-created synthetic integration sheet."""

import json
import re
from urllib.parse import quote

from app.applications.domain import ApplicationError, NewApplication
from app.integrations.sheets_sandbox import EVENT_HEADERS, QUEUE_HEADERS, SheetsQueueAdapter

TITLE = "CareerPilot Integration Sandbox"
ROOT_URL = "https://sheets.googleapis.com/v4/spreadsheets"
TABS = {
    "Queue": QUEUE_HEADERS,
    "Events": EVENT_HEADERS,
    "Budget": ["budget_id", "config_json", "usage_json", "mode"],
    "Readme": ["notice"],
}


def request_json(client, credentials, method, url, **kwargs):
    try:
        with client.stream(
            method,
            url,
            headers={"Authorization": "Bearer " + credentials.token},
            timeout=20,
            follow_redirects=False,
            **kwargs,
        ) as response:
            if response.status_code != 200:
                raise ApplicationError("sandbox_sheet_http_" + str(response.status_code))
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 2_000_000:
                    raise ApplicationError("sandbox_sheet_response_too_large")
            return json.loads(body)
    except ApplicationError:
        raise
    except Exception:
        raise ApplicationError("sandbox_sheet_request_unconfirmed") from None


def creation_body(marker):
    return {
        "properties": {"title": TITLE, "timeZone": "Asia/Kolkata"},
        "developerMetadata": [
            {
                "metadataKey": "careerpilot_integration_sandbox",
                "metadataValue": marker,
                "visibility": "DOCUMENT",
                "location": {"spreadsheet": True},
            }
        ],
        "sheets": [
            {
                "properties": {
                    "sheetId": i,
                    "title": name,
                    "gridProperties": {"rowCount": 1002, "columnCount": 15},
                },
                "data": [
                    {
                        "rowData": [
                            {"values": [{"userEnteredValue": {"stringValue": v}} for v in headers]}
                        ]
                    }
                ],
            }
            for i, (name, headers) in enumerate(TABS.items())
        ],
    }


class LiveSandboxSheets:
    integration_sandbox = True

    def __init__(self, client, credentials, receipt, application_ids):
        sid = receipt.get("spreadsheet_id", "")
        if (
            receipt.get("created_by_careerpilot") is not True
            or receipt.get("title") != TITLE
            or not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", sid)
            or not receipt.get("marker")
        ):
            raise ApplicationError("app_created_sandbox_required")
        self.client, self.credentials = client, credentials
        self.receipt = receipt
        self.application_ids = set(application_ids)
        self.base = ROOT_URL + "/" + sid
        data = self.call(
            "GET",
            self.base,
            params={
                "fields": "spreadsheetId,properties(title),"
                "sheets.properties.title,developerMetadata"
            },
        )
        if (
            data.get("spreadsheetId") != sid
            or data.get("properties", {}).get("title") != TITLE
            or {s["properties"]["title"] for s in data.get("sheets", [])} != set(TABS)
            or not any(
                m.get("metadataKey") == "careerpilot_integration_sandbox"
                and m.get("metadataValue") == receipt["marker"]
                for m in data.get("developerMetadata", [])
            )
        ):
            raise ApplicationError("sandbox_sheet_identity_mismatch")

    def call(self, method, url, **kwargs):
        return request_json(self.client, self.credentials, method, url, **kwargs)

    def read(self, tab):
        if tab not in TABS:
            raise ApplicationError("sandbox_tab_required")
        data = self.call(
            "GET",
            self.base + "/values/" + quote(tab + "!A1:O1002", safe=""),
            params={"valueRenderOption": "UNFORMATTED_VALUE"},
        )
        rows = data.get("values", [])
        if not rows or rows[0] != TABS[tab] or len(rows) > 1001:
            raise ApplicationError("sandbox_sheet_schema_or_capacity")
        if any(len(row) != len(TABS[tab]) for row in rows[1:]):
            raise ApplicationError("sandbox_sheet_row_schema")
        return rows

    def write_row(self, tab, number, values):
        if (
            tab not in {"Queue", "Budget", "Readme"}
            or not 2 <= number <= 1001
            or len(values) != len(TABS[tab])
        ):
            raise ApplicationError("sandbox_write_range_required")
        result = self.call(
            "PUT",
            self.base + "/values/" + quote(f"{tab}!A{number}:O{number}", safe=""),
            params={"valueInputOption": "RAW"},
            json={"majorDimension": "ROWS", "values": [values]},
        )
        if result.get("spreadsheetId") != self.receipt["spreadsheet_id"]:
            raise ApplicationError("sandbox_write_identity_mismatch")

    def publish(self, payload, known_versions):
        if payload["application_id"] not in self.application_ids:
            raise ApplicationError("application_not_in_sandbox_run")
        # Only explicitly selected synthetic state, never packages or private profiles.
        NewApplication.model_validate(
            {
                k: payload[k]
                for k in [
                    "candidate_ref",
                    "campaign_ref",
                    "job_key",
                    "company",
                    "title",
                    "application_url",
                    "owner",
                    "mode",
                ]
            }
        )
        rows = self.read("Queue")
        matches = [(i, r) for i, r in enumerate(rows[1:], 2) if r[0] == payload["application_id"]]
        if len(matches) > 1:
            raise ApplicationError("duplicate_sheet_identity")
        number = len(rows) + 1
        if matches:
            number, row = matches[0]
            try:
                remote = json.loads(row[-2])
                version = int(row[1])
                if row != SheetsQueueAdapter.queue_row(remote) or remote != known_versions.get(
                    version
                ):
                    raise ValueError()
            except (ValueError, KeyError, TypeError):
                raise ApplicationError("sheet_version_or_content_conflict") from None
            if version >= payload["version"]:
                return
        expected = SheetsQueueAdapter.queue_row(payload)
        self.write_row("Queue", number, expected)
        if self.read("Queue")[number - 1] != expected:
            raise ApplicationError("sheet_readback_conflict")

    def events(self):
        result = []
        for row in self.read("Events")[1:]:
            try:
                command = json.loads(row[2])
                if command["event_id"] != row[0] or row[1] not in self.application_ids:
                    raise ValueError()
                result.append((row[1], command))
            except (ValueError, TypeError, KeyError):
                raise ApplicationError("invalid_sandbox_event") from None
        return result

    def simulate_event(self, application_id, command):
        # Explicit test harness only; later Bear appends its own Events row.
        if application_id not in self.application_ids or command["action"] not in {
            "claim",
            "result",
        }:
            raise ApplicationError("sandbox_simulation_only")
        row = [command["event_id"], application_id, json.dumps(command, sort_keys=True)]
        existing = [r for r in self.read("Events")[1:] if r[0] == row[0]]
        if existing:
            if existing != [row]:
                raise ApplicationError("event_payload_changed")
            return
        # Do not blindly retry append; callers must re-read by event ID after uncertainty.
        self.call(
            "POST",
            self.base + "/values/Events!A:C:append",
            params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
            json={"values": [row]},
        )
        if [r for r in self.read("Events")[1:] if r[0] == row[0]] != [row]:
            raise ApplicationError("sandbox_event_readback_unconfirmed")
