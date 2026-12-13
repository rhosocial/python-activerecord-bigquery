# src/rhosocial/activerecord/backend/impl/bigquery/mixins/change_suggestions.py
"""Compatibility re-export: the four change-point answers live in ``suggestion``.

The classes and the ``_signature`` helper moved to
``suggestion/change_suggestions.py`` so the implementations sit in the fixed
suggestion namespace. This module declares no method of its own; it only keeps
the old import path working.
"""

from ..suggestion.change_suggestions import (
    BigQueryColumnReorderSuggestionMixin,
    BigQueryPartitionSchemeChangeSuggestionMixin,
    BigQueryTableConstraintChangeSuggestionMixin,
    BigQueryTableIndexChangeSuggestionMixin,
)

__all__ = [
    "BigQueryColumnReorderSuggestionMixin",
    "BigQueryTableConstraintChangeSuggestionMixin",
    "BigQueryTableIndexChangeSuggestionMixin",
    "BigQueryPartitionSchemeChangeSuggestionMixin",
]
