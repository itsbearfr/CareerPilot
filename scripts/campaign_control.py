"""Local emergency stop. Default is a no-connection dry run; never resumes execution."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["stop"])
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        print(json.dumps({"action": "stop", "dry_run": True, "connections": 0}))
        return
    from app.campaigns.store import set_production_stop
    from app.integrations.google_readonly import secure_vault
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    url = secure_vault().get_password("CareerPilot.ApplicationDatabase.v1", "runtime")
    if not url:
        raise ValueError("runtime_credential_unavailable")
    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 5})
    try:
        with sessionmaker(engine).begin() as s:
            result = set_production_stop(s, True)
        print(json.dumps(result))
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Campaign STOP failed; no credential or provider detail disclosed.", file=sys.stderr)
        sys.exit(1)
