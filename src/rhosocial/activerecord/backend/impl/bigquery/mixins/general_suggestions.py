# src/rhosocial/activerecord/backend/impl/bigquery/mixins/general_suggestions.py
"""Compatibility re-export: the non-type suggestion answers live in ``suggestion``.

The CREATE TABLE layout and function answers moved to
``suggestion/create_table_layout_suggestion.py`` and
``suggestion/function_suggestion.py`` so the implementations sit in the fixed
suggestion namespace. This module declares no method of its own; it only keeps
the old import path working.
"""

from ..suggestion.create_table_layout_suggestion import (
    BigQueryCreateTableLayoutSuggestionMixin,
)
from ..suggestion.function_suggestion import BigQueryFunctionSuggestionMixin

__all__ = [
    "BigQueryCreateTableLayoutSuggestionMixin",
    "BigQueryFunctionSuggestionMixin",
]
