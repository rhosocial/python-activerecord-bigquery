# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_build_suggestion.py
"""BigQuery's partition create suggestion.

BigQuery declares partitioning once, at CREATE time, through the table-level
``PARTITION BY`` expression and an optional ``CLUSTER BY`` list. The request's
first definition is the partition expression and ``cluster_keys`` are the
clustering columns; ``keys`` addresses the partitioning columns themselves and
is deliberately not read here, because the clause takes the two lists as
separate arguments.
"""

from __future__ import annotations

from ....suggestion import (
    PartitionBuildRequest,
    PartitionBuildSuggestion,
    PartitionProperty,
)
from ._common import _refused, _valued

__all__ = ["BigQueryPartitionBuildSuggestionMixin"]


class BigQueryPartitionBuildSuggestionMixin:
    """Suggest the table-level PARTITION BY / CLUSTER BY clause at CREATE time."""

    def suggest_partition_build(self, request: PartitionBuildRequest) -> PartitionBuildSuggestion:
        """Suggest the table-level PARTITION BY / CLUSTER BY clause.

        The partitioning strategy carried by ``request.strategy`` is formatted
        from the definition, not from a separate plan field: BigQuery's clause
        is the expression itself.
        """
        from ..expression.query_parts.partition import BigQueryTablePartitionByClause

        definitions = request.definitions
        cluster_by = request.cluster_keys or None
        partition_expression = definitions[0] if definitions else None
        if partition_expression is None and not cluster_by:
            return _refused(
                request,
                PartitionBuildSuggestion,
                reasons={
                    PartitionProperty.STRATEGY: (
                        "no partitioning declaration was supplied to build from"
                    ),
                    PartitionProperty.KEYS: "no clustering keys were supplied",
                    PartitionProperty.DEFINITIONS: "no partition expression was supplied",
                },
            )
        clause = BigQueryTablePartitionByClause(self, partition_expression, cluster_by)
        honoured = []
        reasons = {
            PartitionProperty.COUNT: ("BigQuery's PARTITION BY does not declare a partition count"),
        }
        if partition_expression is not None:
            honoured.extend((PartitionProperty.STRATEGY, PartitionProperty.DEFINITIONS))
        else:
            reasons[PartitionProperty.STRATEGY] = (
                "clustering only; no partition expression was supplied"
            )
            reasons[PartitionProperty.DEFINITIONS] = "no partition expression was supplied"
        if cluster_by:
            honoured.append(PartitionProperty.KEYS)
        else:
            reasons[PartitionProperty.KEYS] = "no clustering keys were supplied"
        return _valued(
            request,
            PartitionBuildSuggestion,
            (clause,),
            honoured=honoured,
            reasons=reasons,
        )
