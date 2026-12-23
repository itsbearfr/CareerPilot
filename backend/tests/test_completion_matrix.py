import runpy
from pathlib import Path

import pytest

ledger = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/capability_status.py"))


def test_duplicate_rejected():
    with pytest.raises(ValueError):
        ledger["unique"]([("CP001", 1), ("CP001", 2)])


@pytest.mark.parametrize("change", ["missing", "orphan", "promotion", "fake", "live"])
def test_unsupported_claim(change):
    data = ledger["read"]("capabilities_final.json")
    validate = ledger["validate"]
    assert validate(data)["capabilities"] == 182
    row = data["capabilities"]["CP152"]
    if change == "missing":
        data["capabilities"].pop("CP001")
    if change == "orphan":
        next(iter(data["requirements"].values())).append("CP999")
    if change == "live":
        row["live_enabled"] = True
    if change in ("promotion", "fake"):
        row.update(
            current="offline_verified",
            implementation="local",
            verified_modes=["offline"],
            blocked_by=[],
        )
        # A previously missing row can now have real proof. Exercise a promotion without it.
        row.pop("proof", None)
        if change == "fake":
            row.update(
                last_verified_revision="a" * 40,
                proof=dict(
                    mode="offline",
                    result="passed",
                    test="scripts/offline_quality.py",
                    report="README.md",
                    assertion="test_unavailable_result",
                ),
            )
    with pytest.raises(ValueError):
        validate(data)
