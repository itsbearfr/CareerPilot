from dataclasses import dataclass, field
from typing import Protocol

from app.core.config import SourceConfig
from app.schemas import NormalizedJob


class SourceError(Exception):
    """Safe error code, never a raw upstream response or credential."""

    def __init__(self, code, evidence=None):
        super().__init__(code)
        self.evidence = evidence or {}


@dataclass
class FetchResult:
    jobs: list[NormalizedJob]
    received: int
    skipped: int
    evidence: dict = field(default_factory=dict)


class JobSource(Protocol):
    def fetch(self, source: SourceConfig) -> FetchResult: ...
