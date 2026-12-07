# src/rhosocial/activerecord/backend/impl/bigquery/mixins/partition_suggestions.py
"""Compatibility re-export: the partition-lifecycle answers live in ``suggestion``.

The per-operation classes moved to ``suggestion/partition_*_suggestion.py`` so
the implementations sit in the fixed suggestion namespace, one operation per
module. This module declares no method of its own; it only keeps the old import
path working.
"""

from ..suggestion import (
    BigQueryPartitionAddSuggestionMixin,
    BigQueryPartitionBuildSuggestionMixin,
    BigQueryPartitionDropSuggestionMixin,
    BigQueryPartitionMergeSuggestionMixin,
    BigQueryPartitionRemovePartitioningSuggestionMixin,
    BigQueryPartitionRetentionSuggestionMixin,
    BigQueryPartitionSplitSuggestionMixin,
    BigQueryPartitionTableDropSuggestionMixin,
)

__all__ = [
    "BigQueryPartitionBuildSuggestionMixin",
    "BigQueryPartitionAddSuggestionMixin",
    "BigQueryPartitionDropSuggestionMixin",
    "BigQueryPartitionRetentionSuggestionMixin",
    "BigQueryPartitionTableDropSuggestionMixin",
    "BigQueryPartitionRemovePartitioningSuggestionMixin",
    "BigQueryPartitionSplitSuggestionMixin",
    "BigQueryPartitionMergeSuggestionMixin",
]
