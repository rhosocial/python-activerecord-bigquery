# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_split_suggestion.py
"""BigQuery's partition split suggestion.

BigQuery has no ``SPLIT PARTITION`` statement; the rows have to be written
into separate tables per range.
"""

from __future__ import annotations

from ....suggestion import (
    PartitionOperation,
    PartitionProperty,
    PartitionRequest,
    PartitionSplitSuggestion,
)
from ._common import _refused

__all__ = ["BigQueryPartitionSplitSuggestionMixin"]


class BigQueryPartitionSplitSuggestionMixin:
    """Refuse splitting a partition by DDL."""

    def suggest_partition_split(self, request: PartitionRequest) -> PartitionSplitSuggestion:
        return _refused(
            request,
            PartitionSplitSuggestion,
            alternatives=(PartitionOperation.BUILD,),
            reasons={
                PartitionProperty.TABLE: "BigQuery has no SPLIT PARTITION statement",
                PartitionProperty.SOURCE: (
                    "no split statement exists to read a source partition"
                ),
                PartitionProperty.TARGET: (
                    "no split statement exists to write target partitions"
                ),
            },
        )
