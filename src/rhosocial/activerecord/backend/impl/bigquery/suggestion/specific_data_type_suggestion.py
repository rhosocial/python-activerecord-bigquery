# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/specific_data_type_suggestion.py
"""BigQuery owns no storage declarations beyond the framework-committed list.

The framework list is answered in ``data_type_suggestion.py``; this module is
its complement, so a backend that later models a Python type of its own adds it
here rather than reopening the framework table.
"""

from rhosocial.activerecord.backend.suggestion.definitions.data_types import (
    SpecificDataTypeRequest,
    SpecificDataTypeSuggestion,
    data_type_answer,
)

__all__ = ["BigQuerySpecificDataTypeSuggestionMixin"]

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_SPECIFIC_DATA_TYPE_REQUEST = SpecificDataTypeRequest()


class BigQuerySpecificDataTypeSuggestionMixin:
    """The empty half of BigQuery's storage-declaration answer."""

    def suggest_specific_data_types(
        self, request: SpecificDataTypeRequest = _DEFAULT_SPECIFIC_DATA_TYPE_REQUEST
    ) -> SpecificDataTypeSuggestion:
        """No backend-owned specific data types."""
        return data_type_answer({}, request, SpecificDataTypeSuggestion)
