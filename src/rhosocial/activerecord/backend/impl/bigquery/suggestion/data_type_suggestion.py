# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/data_type_suggestion.py
"""BigQuery's answer to "what declaration does a bare field get here".

The Python-type -> ``DataType`` table itself is data and stays in
``rhosocial.activerecord.backend.impl.bigquery.mixins.data_type_suggestions``
together with the reasoning behind each entry; it is read lazily inside the
method so this module never imports the mixin package at import time. The
backend-owned extra half lives in ``specific_data_type_suggestion.py``.
"""

from rhosocial.activerecord.backend.suggestion.definitions.data_types import (
    DataTypeEntry,
    DataTypeRequest,
    DataTypeSuggestion,
    data_type_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    type_property_reports,
)

__all__ = ["BigQueryDataTypeSuggestionMixin"]

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_DATA_TYPE_REQUEST = DataTypeRequest()


class BigQueryDataTypeSuggestionMixin:
    """BigQuery's framework-committed storage declarations.

    All framework-committed Python types are answered, none is ``None``, and
    every value is a ``DataType`` this dialect renders. See
    ``mixins/data_type_suggestions.py`` for the table and the evidence level.
    """

    def suggest_data_types(
        self, request: DataTypeRequest = _DEFAULT_DATA_TYPE_REQUEST
    ) -> DataTypeSuggestion:
        """A fresh copy of ``BIGQUERY_DATA_TYPE_SUGGESTIONS`` as typed entries."""
        from ..mixins.data_type_suggestions import BIGQUERY_DATA_TYPE_SUGGESTIONS

        entries = {
            python_type: DataTypeEntry.valued(data_type)
            for python_type, data_type in BIGQUERY_DATA_TYPE_SUGGESTIONS.items()
            if data_type is not None
        }
        reports = type_property_reports(request.requested, request.requested)
        return data_type_answer(entries, request, DataTypeSuggestion, reports)
