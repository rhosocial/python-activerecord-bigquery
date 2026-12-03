# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/specific_data_adapter_suggestion.py
"""BigQuery owns no adapter types beyond the portable baseline."""

from rhosocial.activerecord.backend.suggestion.definitions import (
    SpecificDataAdapterSuggestion,
)

__all__ = ["BigQuerySpecificDataAdapterSuggestionMixin"]


class BigQuerySpecificDataAdapterSuggestionMixin:
    """The empty half of BigQuery's adapter answer."""

    def suggest_specific_data_adapters(self) -> SpecificDataAdapterSuggestion:
        """No backend-owned extra adapter types."""
        return SpecificDataAdapterSuggestion(table={})
