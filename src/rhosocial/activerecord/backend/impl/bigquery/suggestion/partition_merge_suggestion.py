# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_merge_suggestion.py
"""BigQuery's partition merge suggestion.

BigQuery has no ``MERGE PARTITIONS`` statement; the rows have to be rewritten
into one partition by recreating the table.
"""

from __future__ import annotations

from ....suggestion import (
    PartitionMergeSuggestion,
    PartitionOperation,
    PartitionProperty,
    PartitionRequest,
)
from ._common import _refused

__all__ = ["BigQueryPartitionMergeSuggestionMixin"]


class BigQueryPartitionMergeSuggestionMixin:
    """Refuse merging partitions by DDL."""

    def suggest_partition_merge(self, request: PartitionRequest) -> PartitionMergeSuggestion:
        return _refused(
            request,
            PartitionMergeSuggestion,
            alternatives=(PartitionOperation.BUILD,),
            reasons={
                PartitionProperty.STRATEGY: (
                    "BigQuery has no MERGE PARTITIONS statement"
                ),
            },
        )
