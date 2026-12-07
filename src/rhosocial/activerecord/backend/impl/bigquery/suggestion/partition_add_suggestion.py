# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_add_suggestion.py
"""BigQuery's partition add suggestion.

BigQuery has no ``ADD PARTITION`` statement: a partition exists only once rows
carrying its key land in it, so the closest operation is the table build that
declares the partitioning in the first place.
"""

from __future__ import annotations

from ....suggestion import (
    PartitionAddSuggestion,
    PartitionOperation,
    PartitionProperty,
    PartitionRequest,
)
from ._common import _refused

__all__ = ["BigQueryPartitionAddSuggestionMixin"]


class BigQueryPartitionAddSuggestionMixin:
    """Refuse explicit partition addition; partitions appear with their rows."""

    def suggest_partition_add(self, request: PartitionRequest) -> PartitionAddSuggestion:
        return _refused(
            request,
            PartitionAddSuggestion,
            alternatives=(PartitionOperation.BUILD,),
            reasons={
                PartitionProperty.TABLE: "BigQuery has no ADD PARTITION statement",
                PartitionProperty.DEFINITIONS: (
                    "there is no add to declare definitions in"
                ),
            },
        )
