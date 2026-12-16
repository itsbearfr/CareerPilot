"""Reproduce a synthetic browser preview. No real URLs, credentials, database or submit option."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.browser.local import LocalBrowser  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portal", choices=["greenhouse", "lever", "ashby", "all"], default="all")
    parser.add_argument("--resume", choices=["ai", "sde"], default="ai")
    parser.add_argument("--manual-confirmations", action="store_true")
    args = parser.parse_args()
    folder = ROOT / "private/phase5" / datetime.now(UTC).strftime("preview_%Y%m%dT%H%M%S%f")
    folder.mkdir(parents=True)
    reports = []
    styles = ["greenhouse", "lever", "ashby"] if args.portal == "all" else [args.portal]
    for style in styles:
        with LocalBrowser(style, manual=args.manual_confirmations) as browser:
            preview = browser.preview(args.resume)
            result = browser.fill_preview(preview, preview["preview_sha256"])
            browser.page.screenshot(path=str(folder / (style + ".png")), full_page=True)
            (folder / (style + ".json")).write_text(
                json.dumps({"preview": preview, "result": result}, indent=2) + "\n"
            )
            reports.append({"portal": style, **result})
    (folder / "verification.json").write_text(json.dumps(reports, indent=2) + "\n")
    print(
        json.dumps(
            {
                "mode": "local_mock_only",
                "portals": len(reports),
                "submission_attempts": 0,
                "report_folder": str(folder),
            }
        )
    )


if __name__ == "__main__":
    main()
