# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_table_drop_suggestion.py
"""BigQuery's whole-partitioned-table drop suggestion."""

from __future__ import annotations

from ....suggestion import (
    PartitionOperation,
    PartitionTableDropRequest,
    PartitionTableDropSuggestion,
    SuggestionAnswerStatus,
)

__all__ = ["BigQueryPartitionTableDropSuggestionMixin"]


class BigQueryPartitionTableDropSuggestionMixin:
    """Adapt this backend's DROP TABLE answer to the partition operation value."""

    def suggest_partition_table_drop(
        self, request: PartitionTableDropRequest
    ) -> PartitionTableDropSuggestion:
        answer = self.suggest_drop_table(request)
        refused = answer.status is SuggestionAnswerStatus.REFUSED
        return PartitionTableDropSuggestion(
            status=answer.status,
            state=answer.state,
            operations=answer.statements,
            alternatives=(PartitionOperation.TABLE_DROP,) if refused else (),
            property_reports=answer.property_reports,
        )
