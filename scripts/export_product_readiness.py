"""Export private local preparation records and non-personal verification metadata."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.applications.domain import digest  # noqa: E402
from app.dashboard.product import PlanningState  # noqa: E402
from local_mvp import engine_for_mvp  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402


def main():
    engine = engine_for_mvp()
    try:
        with Session(engine) as s:
            row = s.get(PlanningState, "operator")
            packages = row.data["packages"] if row else []
        for package in packages:
            if (
                digest({k: v for k, v in package.items() if k != "package_hash"})
                != package["package_hash"]
            ):
                raise ValueError("package_integrity_changed")
        (ROOT / "private/milestone2_readiness/prepared_packages.json").write_text(
            json.dumps(packages, indent=2), encoding="utf-8"
        )
        report = [
            {
                "company": p["company"],
                "title": p["title"],
                "url": p["url"],
                "version": p["version"],
                "track": p["track"],
                "package_sha256": p["package_hash"],
                "resume_family": (p["resume"] or {}).get("family"),
                "form_bound": p["form_bound"],
                "blockers": p["blockers"],
                "submission_authorized": False,
            }
            for p in packages
        ]
        (ROOT / "docs/product_preparation_results.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
