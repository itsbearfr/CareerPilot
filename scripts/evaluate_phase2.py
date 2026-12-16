"""Evaluate the checked-in synthetic matching cases without network or credentials."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.matching.evaluation import evaluate  # noqa: E402

if __name__ == "__main__":
    report = evaluate(ROOT / "evaluation/phase2_cases.json")
    print(json.dumps(report, indent=2))
    sys.exit(0 if report["accuracy"] == 1 else 1)
