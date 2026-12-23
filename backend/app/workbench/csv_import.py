"""Parse local public listings into the existing review contract. Never open a URL."""

import csv
from datetime import date
from io import StringIO

from pydantic import Field, ValidationError

from app.opportunities.identity import identify
from app.workbench.common import Revision
from app.workbench.discovery import Batch, Listing

REQUIRED = {"company", "title", "application_url"}
HEADERS = set(Listing.model_fields) - {"route", "closed"}
LIMIT = 65536


class Upload(Revision):
    text: str = Field(max_length=LIMIT)
    source: str = Field(max_length=32)
    board: str = Field(max_length=80)


def parse(text, source, board):
    def reject(line, reason):
        return None, [dict(line=line, reason=reason)]

    if len(text.encode("utf8")) > LIMIT or "\x00" in text:
        return reject(1, "Use UTF-8 text up to 64 KiB without binary content.")
    reader = csv.reader(StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        config = Batch(source=source, board=board)
        names = [key.strip().lower() for key in next(reader, [])]
        if not REQUIRED <= set(names) <= HEADERS or len(set(names)) != len(names):
            return reject(1, "Check required, duplicate or unsupported column names.")
        errors = []
        jobs = []
        seen = set()
        for row in reader:
            if len(jobs) + len(errors) >= 50:
                return reject(reader.line_num, "Split the file into groups of at most 50 listings.")
            try:
                attrs = {
                    key: value.strip()
                    for key, value in zip(names, row, strict=True)
                    if value.strip()
                }
                if any(v.startswith(("=", "+", "-", "@")) for v in attrs.values()):
                    raise ValueError
                for key in ("graduates", "required_skills", "countries"):
                    if key in attrs:
                        attrs[key] = [v.strip() for v in attrs[key].split("|")]
                        if any(not v or len(v) > 160 for v in attrs[key]):
                            raise ValueError
                for key in ("posted_at", "deadline"):
                    if key in attrs:
                        date.fromisoformat(attrs[key])
                if any(k in attrs for k in ("amount", "period", "currency")):
                    if (
                        not all(k in attrs for k in ("amount", "period", "currency"))
                        or attrs["period"] == "unknown"
                    ):
                        raise ValueError
                for key in ("amount", "duration_months"):
                    if key in attrs:
                        value = attrs[key]
                        if not value.isascii() or not value.isdecimal() or len(value) > 10:
                            raise ValueError
                        attrs[key] = int(value)
                if "graduates" in attrs:
                    years = attrs["graduates"]
                    if not all(
                        year.isascii() and year.isdecimal() and len(year) == 4 for year in years
                    ):
                        raise ValueError
                    attrs["graduates"] = [int(y) for y in years]
                listing = Listing.model_validate(attrs)
                ident = identify(
                    dict(
                        listing.model_dump(),
                        source=config.source,
                        board=config.board,
                        is_fixture=False,
                    )
                )
                keys = {ident.canonical_id, ident.canonical_url or listing.application_url}
                if seen & keys:
                    errors.append(
                        dict(line=reader.line_num, reason="Duplicate listing in this file.")
                    )
                    continue
                seen.update(keys)
                jobs.append(listing)
            except (ValidationError, ValueError):
                errors.append(
                    dict(
                        line=reader.line_num,
                        reason="Check column count, values and public HTTPS URL.",
                    )
                )
        if errors:
            return None, errors
        if not jobs:
            return reject(1, "Include at least one listing below the header.")
        return Batch(source=source, board=board, jobs=jobs), []
    except (csv.Error, ValidationError):
        return reject(reader.line_num or 1, "Check CSV quoting, source and board.")
