# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_pruning_suggestion.py
"""BigQuery's answer to whether an operation will prune its partitions.

Efficiency advice: the value names the decision and the route the caller can
take. It never rewrites the statement and never carries the values such a
rewrite would need, and it never refuses -- a not-used verdict makes the
caller warn and run the statement unoptimized.

BigQuery prunes on a predicate over the partitioning column. The partitioning
is one of the documented types -- time-unit column partitioning
(``PARTITION BY DATE(col)``, ``TIMESTAMP_TRUNC(col, DAY)`` and siblings),
integer range partitioning (``PARTITION BY RANGE_BUCKET(col,
GENERATE_ARRAY(...))``) and ingestion-time partitioning (``PARTITION BY
_PARTITIONTIME``) -- and for the two column-partitioning forms an equality or
a range over the column itself selects the partitions, while a function of it
does not.

``CLUSTER BY`` is a separate layout axis and gets no verdict here: clustering
narrows the blocks a pruned query reads, but it never makes an unfiltered
query read less data, so it changes no branch of the decision tree and no
reason. The request carries no clustering fact, so the answer cannot depend
on one.

The ``require_partition_filter`` table option is a declaration fact the
request carries, not a gate this answer invents: BigQuery refuses an
unfiltered query against a table that declares it, so a not-used verdict
records that refusal in its reason instead of quietly reporting a query the
engine will reject. The advice reports the gate; it does not refuse.
"""

from rhosocial.activerecord.backend.suggestion.definitions import (
    ConstraintKind,
    PartitionPruningFallback,
    PartitionPruningRequest,
    PartitionPruningSuggestion,
    PartitionStrategy,
    PruningVerdict,
)

__all__ = ["BigQueryPartitionPruningSuggestionMixin"]


#: The condition shapes a predicate on a partitioning column can take and
#: still prune: an equality selects one partition, a range selects the span.
_PRUNING_SHAPES = frozenset({ConstraintKind.EQUALITY, ConstraintKind.RANGE})

#: The declared strategy words whose partitioning is over ranges of the key
#: column's values -- BigQuery's integer range partitioning. The route that
#: prunes such a table is a range over the column; every other declared
#: strategy is a time-unit column partitioning, whose partitions are one per
#: time unit and are selected by an equality.
_RANGE_STRATEGIES = frozenset({PartitionStrategy.RANGE, PartitionStrategy.RANGE_COLUMNS})


class BigQueryPartitionPruningSuggestionMixin:
    """Answer whether a DQL/DML operation will use the partition layout."""

    def suggest_partition_pruning(
        self, request: PartitionPruningRequest
    ) -> PartitionPruningSuggestion:
        """Whether the described operation prunes, and what to do if it does not.

        The decision tree, all of it over declaration facts (the declared
        strategy word is read only to name the route when no key column is
        constrained -- it cannot change a verdict that the constrained columns
        already decide):

        * a partition key column constrained with an equality or a range
          (a predicate over the partitioning column itself) → ``USED``: the
          declared layout does the work.
        * a partition key column constrained with another shape -- a function
          of the partition column, or the ingestion-time pseudo-column
          ``_PARTITIONTIME`` → ``NOT_USED`` with ``SUPPLY_KEY_COLUMN``, naming
          the declared partition column: the column to address is not what
          the statement addresses.
        * no partition key column constrained → ``NOT_USED`` with
          ``SUPPLY_RANGE`` for a range partitioning and ``SUPPLY_EQUALITY``
          for a time-unit one. When ``request.required_filter`` is true the
          reason records that the engine refuses an unfiltered query; the
          table option is the gate, reported here rather than refused.
        * no partition key column constrained *and* no declared strategy word
          this vocabulary names → ``UNKNOWN``: which route would prune is
          unknowable, and the honest answer is never reported as ``USED``.

        Args:
            request: the declaration facts -- the partition key columns, the
                declared strategy word, the key columns the statement's
                conditions mention and the shape of each. No value travels.

        Returns:
            The verdict, and for a not-used answer the fallback kind and the
            reason a caller can act on.
        """
        if any(
            request.constraint_kinds.get(name) in _PRUNING_SHAPES for name in request.constrained
        ):
            return PartitionPruningSuggestion(verdict=PruningVerdict.USED)
        columns = ", ".join(request.key_columns)
        if request.constrained:
            mentioned = ", ".join(request.constrained)
            return PartitionPruningSuggestion(
                verdict=PruningVerdict.NOT_USED,
                alternatives=(PartitionPruningFallback.SUPPLY_KEY_COLUMN,),
                reason=(
                    f"the condition on {mentioned} does not prune: BigQuery "
                    f"prunes on an equality or a range over the partition "
                    f"column {columns} itself, not on a function of it and "
                    f"not on the ingestion-time pseudo-column _PARTITIONTIME"
                ),
            )
        if request.strategy is None:
            return PartitionPruningSuggestion(
                verdict=PruningVerdict.UNKNOWN,
                reason=(
                    "the partition declaration carries no strategy word this "
                    "vocabulary names, so which predicate would prune is "
                    "unknown"
                ),
            )
        alternative = (
            PartitionPruningFallback.SUPPLY_RANGE
            if request.strategy in _RANGE_STRATEGIES
            else PartitionPruningFallback.SUPPLY_EQUALITY
        )
        gate = ""
        if request.required_filter:
            gate = (
                "; the table declares require_partition_filter, so BigQuery "
                "refuses an unfiltered query against it -- the predicate is a "
                "gate the engine enforces, not an optimisation"
            )
        return PartitionPruningSuggestion(
            verdict=PruningVerdict.NOT_USED,
            alternatives=(alternative,),
            reason=(
                f"the query constrains none of the partition key column(s) "
                f"{columns}: BigQuery reads every partition instead of the "
                f"one(s) those columns select ({alternative}){gate}"
            ),
        )
