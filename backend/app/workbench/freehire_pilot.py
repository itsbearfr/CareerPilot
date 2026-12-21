"""One private, disposable India search. Candidate evidence is not a live grant."""

import json
import os
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from uuid import UUID

from app.adapters.aggregators import urls
from app.applications.domain import digest
from app.core.config import SourceFile

ID = "product-freehire-india"
REFERENCE = "freehire-personal-india-2026-12-22"
ROBOTS = "https://freehire.me/robots.txt"
SEARCH = (
    "https://freehire.me/api/v1/agent/jobs/search?"
    "q=title%3A%22AI+intern%22+OR+title%3A%22software+intern%22+OR+"
    "title%3A%22machine+learning+intern%22+OR+title%3A%22backend+intern%22+OR+"
    "title%3A%22full+stack+intern%22&limit=25&offset=0&description_format=text&countries=in"
)
CONFIG = Path(__file__).resolve().parents[3] / "config"


@dataclass(frozen=True)
class Review:
    reference: str = REFERENCE
    source: str = ID
    reviewed: str = "2026-12-22"
    terms: str = "FreeHire Terms of Service (2026-10-28), Data licence for API plans"
    api: str = "FreeHire API reference, Authentication and API plans"
    purpose: str = "One person's noncommercial job search in one private local disposable workspace"
    operation: str = "Unauthenticated GET, agent job search, India, first page only"
    limits: str = (
        "Transient local inspection with attribution and upstream restrictions. "
        "No distribution, publication, shared product, training, history or link traversal."
    )
    revoked: bool = False
    expires: str | None = None


# User-supplied evidence, scoped only to this reviewed search. No remote review at runtime.
REVIEWS = {REFERENCE: Review()}
RECEIPT = CONFIG.parent / "private" / "freehire-india-20261222.used"


def resolve(reference):
    record = REVIEWS.get(reference)
    if (
        not record
        or record.revoked
        or (record.expires and record.expires < date.today().isoformat())
    ):
        return None
    return record if record == Review() else None


def candidate(recorded):
    registry = SourceFile.model_validate_json(
        (CONFIG / "product_discovery_sources.json").read_bytes()
    )
    source = next((s for s in registry.sources if s.id == ID), None)
    campaigns = json.loads((CONFIG / "campaign_source_registry.json").read_bytes())
    matching = [s for s in campaigns["sources"] if s["id"] == ID]
    if (
        not source
        or source.adapter != "freehire"
        or source.board != "india"
        or source.mode != "live"
        or not source.live_enabled
        or source.provenance != "https://freehire.me/openapi.yaml"
        or source.permission_reference not in {None, REFERENCE}
        or campaigns.get("freehire_use")
        != "Private personal use only; no republishing or /go requests."
        or len(matching) != 1
        or matching[0].get("url") != source.provenance
        or matching[0].get("mechanism") != "freehire"
        or matching[0].get("enabled") is not True
    ):
        raise ValueError("freehire_registry_unavailable")
    narrowed = source.model_copy(
        update=dict(
            mode="fixture" if recorded else source.mode,
            live_enabled=False if recorded else source.live_enabled,
            permission_reference=REFERENCE,
            max_requests=min(1, source.max_requests),
            page_size=min(25, source.page_size),
            timeout_seconds=min(10.0, source.timeout_seconds),
            max_response_bytes=min(2097152, source.max_response_bytes),
            max_run_seconds=min(60.0, source.max_run_seconds),
            min_interval_seconds=max(3.0, source.min_interval_seconds),
        )
    )
    if urls(narrowed) != [SEARCH]:
        raise ValueError("freehire_registered_query_changed")
    return narrowed


def proposal(recorded):
    review = resolve(REFERENCE)
    if not review:
        raise ValueError("freehire_evidence_unavailable")
    return digest(
        [
            asdict(review),
            candidate(recorded).model_dump(),
            ROBOTS,
            SEARCH,
            "two GETs in order, at least 10 seconds apart, no retries or redirects",
            "one invocation, 60 second cooldown, temporary loopback member, no export",
            "one interactive session, 600 seconds, automatic cleanup, retain spent operation ID",
        ]
    )


@dataclass(frozen=True)
class Pilot:
    owner: str
    fingerprint: str
    recorded: bool
    receipt: Path | None = None

    @property
    def operation(self):
        return str(UUID(digest([self.fingerprint, self.owner])[:32]))

    def flag_uncertain(self, attempts):
        """Retain only non-content review evidence when transient journals are discarded."""
        if self.recorded or self.receipt != RECEIPT or RECEIPT.is_symlink():
            raise ValueError("private_receipt_required")
        count = str(attempts) if type(attempts) is int and 0 <= attempts <= 2 else "unknown"
        with RECEIPT.open("r+", encoding="ascii") as f:
            if f.read().strip() != self.operation:
                raise ValueError("unexpected_receipt")
            f.write(f"review_required attempts={count}\n")
            f.flush()
            os.fsync(f.fileno())

    def reason(self, source, recorded):
        if not resolve(source.permission_reference):
            return "permission_reference_required"
        try:
            if not recorded and (
                self.receipt != RECEIPT
                or RECEIPT.is_symlink()
                or RECEIPT.read_text("ascii").strip() != self.operation
            ):
                return "dedicated_session_required"
            if (
                recorded != self.recorded
                or source != candidate(recorded)
                or proposal(recorded) != self.fingerprint
            ):
                return "pilot_scope_changed"
        except (ValueError, OSError, KeyError, TypeError):
            return "pilot_scope_changed"
        return None


def rehearsal(owner):
    return Pilot(owner, proposal(True), True)


def consume_once(owner, approval):
    """Single invocation receipt outside the disposable data. Never clear on failure."""
    if not owner or owner == "operator" or approval != proposal(False):
        raise ValueError("exact_personal_approval_required")
    if RECEIPT.parent.resolve() != RECEIPT.parent:
        raise ValueError("private_root_required")
    pilot = Pilot(owner, approval, False, RECEIPT)
    with RECEIPT.open("x", encoding="ascii") as f:
        f.write(pilot.operation + "\n")
        f.flush()
        os.fsync(f.fileno())
    return pilot
