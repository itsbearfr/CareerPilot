"""Reprocess retained public responses offline; never repeats an HTTP request."""

import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.applications.budgets import Limits, configure, reserve, settle  # noqa: E402
from app.applications.domain import Owner, digest  # noqa: E402
from app.dashboard.discovery import project  # noqa: E402
from app.dashboard.product import state  # noqa: E402
from app.models import CampaignBudget  # noqa: E402
from app.schemas import NormalizedJob  # noqa: E402
from local_mvp import engine_for_mvp  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


def main():
    directory = ROOT / "private/product_discovery"
    latest = max(directory.glob("*/journal.json"), key=lambda p: p.stat().st_mtime)
    captured = json.loads(latest.read_text("utf-8"))
    profile = json.loads(
        (ROOT / "private/milestone2_readiness/product_inputs.json").read_text("utf-8")
    )["profile"]
    sessions = sessionmaker(engine_for_mvp())
    rows = []
    with sessions.begin() as s:
        if not s.get(CampaignBudget, "sandbox-product-preparation"):
            configure(s, "sandbox-product-preparation", Limits())
        for source in captured["results"]:
            for raw in source.get("jobs", []):
                row = project(NormalizedJob.model_validate(raw), profile)
                for match in row["matching"]:
                    r = reserve(
                        s,
                        "sandbox-product-preparation",
                        "eligibility",
                        digest(raw) + ":" + match["track"],
                        Owner.CAREERPILOT,
                    )
                    settle(s, r.id, "confirmed", "sandbox://local-evaluation/" + digest(raw))
                rows.append(row)
        current = state(s)
        data = deepcopy(current.data)
        data["offline_projection_recovery"] = {
            "source_run": captured["id"],
            "listings": len(rows),
            "evaluations": sum(len(j["matching"]) for j in rows),
            "new_requests": 0,
            "raw_journal_unchanged": True,
        }
        current.data, current.version = data, current.version + 1
    path = directory / "catalog.json"
    existing = json.loads(path.read_text("utf-8")) if path.exists() else []
    merged = {j["application_url"]: j for j in existing}
    merged.update({j["application_url"]: j for j in rows})
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(list(merged.values()), indent=2), "utf-8")
    temp.replace(path)
    report = {
        "public_requests": len(captured["requests"]),
        "new_reprojection_requests": 0,
        "listings": len(rows),
        "evaluations": sum(len(j["matching"]) for j in rows),
        "sources": [
            {
                "source": s["source"],
                "received": s.get("received"),
                "relevant": s.get("relevant"),
                "status": s["status"],
            }
            for s in captured["results"]
        ],
        "automatic_submissions": 0,
        "raw_journal_unchanged": True,
    }
    (ROOT / "docs/product_discovery_verification.json").write_text(
        json.dumps(report, indent=2), "utf-8"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    main()
