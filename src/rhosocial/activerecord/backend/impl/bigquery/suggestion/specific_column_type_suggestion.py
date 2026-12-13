# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/specific_column_type_suggestion.py
"""BigQuery owns no column classes beyond the framework-committed list."""

from rhosocial.activerecord.backend.suggestion.definitions import (
    SpecificColumnTypeSuggestion,
)

__all__ = ["BigQuerySpecificColumnTypeSuggestionMixin"]


class BigQuerySpecificColumnTypeSuggestionMixin:
    """The empty half of BigQuery's column-type answer."""

    def suggest_specific_column_types(self) -> SpecificColumnTypeSuggestion:
        """No backend-owned specific column types."""
        return SpecificColumnTypeSuggestion(table={})
