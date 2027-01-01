"""Optional user-invoked public README preview. Never run by the desktop shortcut."""

import argparse
import sys

import httpx
import personal_desktop as desktop


def arguments():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repository", required=True, help="Exact public owner/repository")
    parser.add_argument("--revision", required=True, help="Exact 40-character lowercase commit ID")
    parser.add_argument(
        "--read-public-readme-once",
        action="store_true",
        required=True,
        help="Authorize one anonymous metadata GET and one README.md GET at this commit",
    )
    return parser.parse_args()


def main():
    args = arguments()
    desktop.validate()
    desktop.environment()
    from app.workbench.library import Repository
    from app.workbench.project_reader import PreparedPreview, PublicReader

    selected = Repository(name=args.repository, revision=args.revision, path="README.md")
    with desktop.exclusive():
        desktop.check_port(desktop.PORT)
        desktop.check_port(8022)
        desktop.installed_browser()
        # Fetch before opening the private database. The live client is closed
        # before the offline host receives the single-use snapshot.
        preview = PreparedPreview(
            PublicReader(selected, httpx.HTTPTransport(retries=0, trust_env=False))
        )
    print("Open Studio and preview the selected project within five minutes.")
    desktop.main(["open"], preview=preview)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print(
            "Preview unavailable. Check the public commit and close other sessions.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
