"""Generate local secrets without printing them or overwriting existing settings."""

import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
target = root / ".env"
password = secrets.token_hex(24)
contents = (
    f"POSTGRES_PASSWORD={password}\n"
    f"DISCOVERY_API_KEY={secrets.token_hex(32)}\n"
    f"N8N_ENCRYPTION_KEY={secrets.token_hex(32)}\n"
    f"DATABASE_URL=postgresql+psycopg://careerpilot:{password}"
    "@127.0.0.1:5432/careerpilot?connect_timeout=5\n"
    "SOURCE_CONFIG=config/sources.json\nTIMEZONE=Asia/Kolkata\nDRY_RUN=true\n"
)
try:
    with target.open("x", encoding="utf-8") as file:
        file.write(contents)
except FileExistsError:
    print("Existing .env preserved.")
else:
    print("Created ignored .env with random local secrets.")
