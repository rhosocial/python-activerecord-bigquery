# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_retention_suggestion.py
"""BigQuery's partition retention suggestion.

Expiry is a table-level option (``partition_expiration_days``), not a
partition-level statement; retiring individual partitions means dropping them.
"""

from __future__ import annotations

from ....suggestion import (
    PartitionOperation,
    PartitionProperty,
    PartitionRetentionRequest,
    PartitionRetentionSuggestion,
)
from ._common import _refused

__all__ = ["BigQueryPartitionRetentionSuggestionMixin"]


class BigQueryPartitionRetentionSuggestionMixin:
    """Refuse partition-level retention DDL; it is a table option."""

    def suggest_partition_retention(
        self, request: PartitionRetentionRequest
    ) -> PartitionRetentionSuggestion:
        return _refused(
            request,
            PartitionRetentionSuggestion,
            alternatives=(PartitionOperation.DROP,),
            reasons={
                PartitionProperty.STRATEGY: (
                    "partition expiry is a table-level option, not a partition statement"
                ),
                PartitionProperty.CUTOFF: (
                    "there is no partition retention statement to apply a cutoff to"
                ),
                PartitionProperty.TABLE: (
                    "there is no partition retention statement to target a table with"
                ),
            },
        )
