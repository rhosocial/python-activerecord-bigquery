# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/data_type_suggestion.py
"""BigQuery's answer to "what declaration does a bare field get here".

The Python-type -> ``DataType`` table itself is data and stays in
``rhosocial.activerecord.backend.impl.bigquery.mixins.data_type_suggestions``
together with the reasoning behind each entry; it is read lazily inside the
method so this module never imports the mixin package at import time. The
backend-owned extra half lives in ``specific_data_type_suggestion.py``.
"""

from rhosocial.activerecord.backend.suggestion.definitions import (
    DataTypeSuggestion,
)

__all__ = ["BigQueryDataTypeSuggestionMixin"]


class BigQueryDataTypeSuggestionMixin:
    """BigQuery's framework-committed storage declarations.

    All framework-committed Python types are answered, none is ``None``, and
    every value is a ``DataType`` this dialect renders. See
    ``mixins/data_type_suggestions.py`` for the table and the evidence level.
    """

    def suggest_data_types(self) -> DataTypeSuggestion:
        """A fresh copy of ``BIGQUERY_DATA_TYPE_SUGGESTIONS``."""
        from ..mixins.data_type_suggestions import BIGQUERY_DATA_TYPE_SUGGESTIONS

        return DataTypeSuggestion(table=dict(BIGQUERY_DATA_TYPE_SUGGESTIONS))
