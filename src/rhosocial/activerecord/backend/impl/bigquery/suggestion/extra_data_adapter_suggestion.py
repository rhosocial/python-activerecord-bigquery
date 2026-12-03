# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/extra_data_adapter_suggestion.py
"""BigQuery owns no adapter types beyond the portable baseline."""

from rhosocial.activerecord.backend.suggestion.definitions import (
    ExtraDataAdapterSuggestion,
)

__all__ = ["BigQueryExtraDataAdapterSuggestionMixin"]


class BigQueryExtraDataAdapterSuggestionMixin:
    """The empty half of BigQuery's adapter answer."""

    def suggest_extra_data_adapters(self) -> ExtraDataAdapterSuggestion:
        """No backend-owned extra adapter types."""
        return ExtraDataAdapterSuggestion(table={})
