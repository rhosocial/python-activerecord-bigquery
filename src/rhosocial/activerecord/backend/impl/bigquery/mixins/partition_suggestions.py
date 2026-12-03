# src/rhosocial/activerecord/backend/impl/bigquery/mixins/partition_suggestions.py
"""Compatibility re-export: the partition-lifecycle answers live in ``suggestion``.

The classes and the ``_get`` helper moved to
``suggestion/partition_suggestions.py`` so the implementations sit in the fixed
suggestion namespace. This module declares no method of its own; it only keeps
the old import path working.
"""

from ..suggestion.partition_suggestions import (
    BigQueryPartitionAddSuggestionMixin,
    BigQueryPartitionBuildSuggestionMixin,
    BigQueryPartitionDropSuggestionMixin,
    BigQueryPartitionMergeSuggestionMixin,
    BigQueryPartitionRetentionSuggestionMixin,
    BigQueryPartitionSplitSuggestionMixin,
    BigQueryPartitionTableAlterSuggestionMixin,
    BigQueryPartitionTableDropSuggestionMixin,
)

__all__ = [
    "BigQueryPartitionBuildSuggestionMixin",
    "BigQueryPartitionAddSuggestionMixin",
    "BigQueryPartitionDropSuggestionMixin",
    "BigQueryPartitionRetentionSuggestionMixin",
    "BigQueryPartitionTableDropSuggestionMixin",
    "BigQueryPartitionTableAlterSuggestionMixin",
    "BigQueryPartitionSplitSuggestionMixin",
    "BigQueryPartitionMergeSuggestionMixin",
]
