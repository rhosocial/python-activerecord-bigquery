# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/specific_data_type_suggestion.py
"""BigQuery owns no storage declarations beyond the framework-committed list.

The framework list is answered in ``data_type_suggestion.py``; this module is
its complement, so a backend that later models a Python type of its own adds it
here rather than reopening the framework table.
"""

from rhosocial.activerecord.backend.suggestion.definitions import (
    SpecificDataTypeSuggestion,
)

__all__ = ["BigQuerySpecificDataTypeSuggestionMixin"]


class BigQuerySpecificDataTypeSuggestionMixin:
    """The empty half of BigQuery's storage-declaration answer."""

    def suggest_specific_data_types(self) -> SpecificDataTypeSuggestion:
        """No backend-owned specific data types."""
        return SpecificDataTypeSuggestion(table={})
