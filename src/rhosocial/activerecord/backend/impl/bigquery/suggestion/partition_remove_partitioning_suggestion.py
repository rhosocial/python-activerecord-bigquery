# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_remove_partitioning_suggestion.py
"""BigQuery's partition remove-partitioning suggestion.

Partitioning is fixed when the table is created; removing it means rebuilding
the table without the declaration.
"""

from __future__ import annotations

from ....suggestion import (
    PartitionOperation,
    PartitionProperty,
    PartitionRemovePartitioningRequest,
    PartitionRemovePartitioningSuggestion,
)
from ._common import _refused

__all__ = ["BigQueryPartitionRemovePartitioningSuggestionMixin"]


class BigQueryPartitionRemovePartitioningSuggestionMixin:
    """Refuse in-place removal; the table has to be recreated."""

    def suggest_partition_remove_partitioning(
        self, request: PartitionRemovePartitioningRequest
    ) -> PartitionRemovePartitioningSuggestion:
        return _refused(
            request,
            PartitionRemovePartitioningSuggestion,
            alternatives=(PartitionOperation.REBUILD,),
            reasons={
                PartitionProperty.TABLE: (
                    "BigQuery cannot change a table's partitioning in place; "
                    "the table must be recreated"
                ),
            },
        )
