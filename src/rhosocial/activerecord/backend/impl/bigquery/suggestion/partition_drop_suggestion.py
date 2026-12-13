# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_drop_suggestion.py
"""BigQuery's partition drop suggestion.

BigQuery has no ``DROP PARTITION`` statement: a partition is emptied by
deleting the rows it holds, and the declaration itself is part of the table.
"""

from __future__ import annotations

from ....suggestion import (
    PartitionDropRequest,
    PartitionDropSuggestion,
    PartitionOperation,
    PartitionProperty,
)
from ._common import _refused

__all__ = ["BigQueryPartitionDropSuggestionMixin"]


class BigQueryPartitionDropSuggestionMixin:
    """Refuse explicit partition removal; delete or expire the rows instead."""

    def suggest_partition_drop(self, request: PartitionDropRequest) -> PartitionDropSuggestion:
        return _refused(
            request,
            PartitionDropSuggestion,
            alternatives=(PartitionOperation.BUILD,),
            reasons={
                PartitionProperty.TABLE: "BigQuery has no DROP PARTITION statement",
                PartitionProperty.NAMES: "there is no drop to name partitions in",
            },
        )
