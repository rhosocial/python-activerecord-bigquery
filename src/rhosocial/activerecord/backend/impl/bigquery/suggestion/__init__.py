# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/__init__.py
"""BigQuery backend-suggestion implementations.

One module per protocol answer: the generic table and its backend-owned
complement are separate modules (``*_suggestion.py`` and
``extra_*_suggestion.py``), and the aggregate names the composition layer
imports live in the compatibility modules under ``mixins``.
"""

from .column_type_suggestion import BigQueryColumnTypeSuggestionMixin
from .data_adapter_suggestion import BigQueryDataAdapterSuggestionMixin
from .data_type_suggestion import BigQueryDataTypeSuggestionMixin
from .dml_returning_suggestion import BigQueryDMLReturningSuggestionMixin
from .specific_column_type_suggestion import BigQuerySpecificColumnTypeSuggestionMixin
from .specific_data_adapter_suggestion import BigQuerySpecificDataAdapterSuggestionMixin
from .specific_data_type_suggestion import BigQuerySpecificDataTypeSuggestionMixin
from .substitute_type_suggestion import BigQuerySubstituteTypeSuggestionMixin

__all__ = [
    "BigQueryColumnTypeSuggestionMixin",
    "BigQuerySpecificColumnTypeSuggestionMixin",
    "BigQueryDataTypeSuggestionMixin",
    "BigQuerySpecificDataTypeSuggestionMixin",
    "BigQueryDataAdapterSuggestionMixin",
    "BigQuerySpecificDataAdapterSuggestionMixin",
    "BigQuerySubstituteTypeSuggestionMixin",
    "BigQueryDMLReturningSuggestionMixin",
]
