import pytest
from app.core.config import Settings, SourceConfig


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        database_url="postgresql+psycopg://test:test@localhost/careerpilot_test",
        discovery_api_key="test-key-" + "x" * 40,
    )


@pytest.fixture
def source():
    return SourceConfig(
        id="demo", adapter="greenhouse", board="demo", company="Synthetic Company", mode="fixture"
    )
