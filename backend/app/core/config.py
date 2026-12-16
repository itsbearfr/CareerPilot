import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SourceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9_-]{1,64}$")
    adapter: Literal["greenhouse", "lever", "ashby", "freehire", "github_tracker"]
    board: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    company: str = Field(min_length=1, max_length=200)
    mode: Literal["fixture", "live"] = "fixture"
    region: Literal["global", "eu"] = "global"
    live_enabled: bool = False
    provenance: str | None = Field(default=None, max_length=500)
    max_requests: int = Field(default=3, ge=1, le=5)
    page_size: int = Field(default=100, ge=1, le=100)
    max_response_bytes: int = Field(default=2_097_152, ge=1024, le=2_097_152)
    timeout_seconds: float = Field(default=10, gt=0, le=10)
    max_run_seconds: float = Field(default=60, gt=0, le=120)
    min_interval_seconds: float = Field(default=1, ge=1, le=60)
    search_query: str = Field(default="intern", max_length=500)
    countries: Literal["in", ""] = "in"
    search_work_mode: Literal["remote", ""] = ""
    permission_reference: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def provider_configuration(self):
        if self.region != "global" and self.adapter != "lever":
            raise ValueError("region_only_supported_for_lever")
        if self.region == "eu" and len(self.board) > 97:
            raise ValueError("eu_board_identifier_too_long")
        if self.adapter != "greenhouse" and self.live_enabled and not self.provenance:
            raise ValueError("live_source_provenance_required")
        return self


class SourceFile(BaseModel):
    sources: list[SourceConfig] = Field(max_length=100)

    @field_validator("sources")
    @classmethod
    def unique_ids(cls, values):
        if len({source.id for source in values}) != len(values):
            raise ValueError("Source IDs must be unique")
        return values


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    database_url: SecretStr
    discovery_api_key: SecretStr = Field(min_length=32)
    source_config: Path = Path("config/sources.json")
    timezone: str = "Asia/Kolkata"
    dry_run: bool = True
    request_timeout_seconds: float = Field(default=10, gt=0, le=30)
    request_attempts: int = Field(default=3, ge=1, le=5)
    request_min_interval_seconds: float = Field(default=1, ge=0.1, le=60)
    source_cooldown_seconds: int = Field(default=60, ge=1, le=86400)

    @field_validator("dry_run")
    @classmethod
    def require_dry_run(cls, value):
        if not value:
            raise ValueError("Phase 1 requires dry-run mode")
        return value

    @field_validator("database_url")
    @classmethod
    def postgres_only(cls, value):
        if not value.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("Use a PostgreSQL psycopg URL")
        return value

    def sources(self) -> dict[str, SourceConfig]:
        data = SourceFile.model_validate(json.loads(self.source_config.read_text("utf-8")))
        return {source.id: source for source in data.sources}
