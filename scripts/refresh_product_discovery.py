"""One standing-authorized public discovery refresh; no uploads or execution transports."""

import json
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
from app.dashboard.api import create_dashboard  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from local_mvp import engine_for_mvp  # noqa: E402


def main():
    engine = engine_for_mvp()
    inputs = json.loads(
        (ROOT / "private/milestone2_readiness/product_inputs.json").read_text("utf-8")
    )
    token = secrets.token_urlsafe(32)
    app = create_dashboard(engine, token, profile=inputs["profile"], public_discovery_enabled=True)
    with TestClient(
        app, base_url="http://127.0.0.1:8011", headers={"Origin": "http://127.0.0.1:8011"}
    ) as client:
        client.post("/login", json={"token": token}).raise_for_status()
        r = client.post("/api/product/discover")
        r.raise_for_status()
        result = r.json()
    # Public counts/errors only; no candidate profile, credentials or raw employer descriptions.
    print(
        json.dumps(
            {
                "requests": result["requests"],
                "evaluated": result["evaluated"],
                "sources": [
                    {
                        k: v
                        for k, v in s.items()
                        if k
                        in {
                            "source",
                            "status",
                            "reason",
                            "received",
                            "relevant",
                            "inserted",
                            "updated",
                            "evaluation_gaps",
                        }
                    }
                    for s in result["results"]
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
