"""Generate an inert SQL review bundle. This command cannot provision or migrate a database."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.applications.production_plan import write_bundle  # noqa: E402

if __name__ == "__main__":
    write_bundle(ROOT / "config/application_ledger")
    print("Prepared config/application_ledger; no database connection or mutation.")
