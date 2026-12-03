# src/rhosocial/activerecord/backend/impl/bigquery/mixins/generated_value_suggestion.py
"""Compatibility re-export: the generated-value answer lives in ``suggestion``.

The class and its reasoning moved to ``suggestion/generated_value_suggestion.py``
so the implementation sits in the fixed suggestion namespace. This module
declares no method of its own; it only keeps the old import path working.
"""

from ..suggestion.generated_value_suggestion import BigQueryGeneratedValueSuggestionMixin

__all__ = ["BigQueryGeneratedValueSuggestionMixin"]
