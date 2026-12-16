from app.adapters.aggregators import AggregatorAdapter
from app.adapters.ashby import AshbyAdapter
from app.adapters.base import SourceError
from app.adapters.greenhouse import GreenhouseAdapter
from app.adapters.lever import LeverAdapter


class AdapterRegistry:
    """Validated provider dispatch; all providers share caller-owned bounded HTTP client."""

    def __init__(self, settings, client):
        self.adapters = {
            "greenhouse": GreenhouseAdapter(settings, client),
            "lever": LeverAdapter(settings, client),
            "ashby": AshbyAdapter(settings, client),
            "freehire": AggregatorAdapter(settings, client),
            "github_tracker": AggregatorAdapter(settings, client),
        }

    def fetch(self, source):
        adapter = self.adapters.get(source.adapter)
        if adapter is None:
            raise SourceError("unsupported_source_adapter")
        return adapter.fetch(source)
