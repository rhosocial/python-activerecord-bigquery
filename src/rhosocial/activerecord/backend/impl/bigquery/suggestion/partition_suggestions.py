# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/partition_suggestions.py
"""BigQuery's eight partition-lifecycle suggestions.

BigQuery's partitioning is declared once at CREATE time through the table-level
``PARTITION BY`` / ``CLUSTER BY`` clause; there is no partition-level DDL (no
ADD/DROP/MERGE/SPLIT/ATTACH partition statement) and no in-place scheme change.
So only the ``build`` and ``table_drop`` intents have a real mechanism:

* ``build`` → the proprietary ``BigQueryTablePartitionByClause`` this backend
  owns, assembled from the request's partition definition and clustering keys.
* ``table_drop`` → ``DROP TABLE`` (dropping the table is the only way to remove
  the partitioning declaration).
* every other intent → the explicit ``False`` state, which a caller reports as
  "this backend has no mechanism" rather than treating it as "no action".

Every answer also explains itself: a refusal carries a ``reason`` and names the
alternative mechanisms BigQuery does offer — by their ``PartitionFallback``
kind, since what the renderer spells for each kind is the renderer's business —
and every answer reports, per property the request asked about, whether it was
honoured. A property the caller never asked about is never reported.
"""

from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.suggestion import PartitionRequest
from rhosocial.activerecord.backend.suggestion.definitions import (
    PartitionAddSuggestion,
    PartitionBuildSuggestion,
    PartitionDropSuggestion,
    PartitionFallback,
    PartitionMergeSuggestion,
    PartitionProperty,
    PartitionRetentionSuggestion,
    PartitionSplitSuggestion,
    PartitionTableAlterSuggestion,
    PartitionTableDropSuggestion,
    partition_property_reports,
)

__all__ = [
    "BigQueryPartitionBuildSuggestionMixin",
    "BigQueryPartitionAddSuggestionMixin",
    "BigQueryPartitionDropSuggestionMixin",
    "BigQueryPartitionRetentionSuggestionMixin",
    "BigQueryPartitionTableDropSuggestionMixin",
    "BigQueryPartitionTableAlterSuggestionMixin",
    "BigQueryPartitionSplitSuggestionMixin",
    "BigQueryPartitionMergeSuggestionMixin",
]


class BigQueryPartitionBuildSuggestionMixin:
    """Suggest the table-level PARTITION BY / CLUSTER BY clause at CREATE time."""

    def suggest_partition_build(self, request: PartitionRequest) -> PartitionBuildSuggestion:
        """Suggest the table-level PARTITION BY / CLUSTER BY clause.

        The request's first definition is the partition expression and its
        ``cluster_keys`` are the clustering columns; ``keys`` addresses the
        partitioning columns themselves and is deliberately *not* read here,
        because on BigQuery the two lists are separate arguments of the clause.
        The partitioning strategy carried by ``request.strategy`` is rendered
        from the definition, not from a separate plan field.
        """
        from ..expression.query_parts.partition import BigQueryTablePartitionByClause

        requested = request.requested
        definitions = request.definitions
        cluster_by = request.cluster_keys or None
        partition_expression = definitions[0] if definitions else None
        if partition_expression is None and not cluster_by:
            reasons = {
                PartitionProperty.STRATEGY: (
                    "no partitioning declaration was supplied to build from"
                ),
                PartitionProperty.KEYS: "no clustering keys were supplied",
                PartitionProperty.DEFINITIONS: "no partition expression was supplied",
            }
            return PartitionBuildSuggestion(
                False,
                reason="no partition expression or clustering keys were supplied",
                property_reports=partition_property_reports(requested, (), reasons),
            )
        clause = BigQueryTablePartitionByClause(self, partition_expression, cluster_by)
        honoured = []
        reasons = {}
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
        return PartitionBuildSuggestion(
            (clause,),
            property_reports=partition_property_reports(requested, honoured, reasons),
        )


class BigQueryPartitionTableDropSuggestionMixin:
    """Suggest dropping the whole table (the only way to remove the declaration)."""

    def suggest_partition_table_drop(
        self, request: PartitionRequest
    ) -> PartitionTableDropSuggestion:
        """Suggest dropping the table, which is the only way to remove its partitioning."""
        from rhosocial.activerecord.backend.expression.statements import (
            DropTableStatement,
        )

        requested = request.requested
        target = request.table
        if isinstance(target, Table):
            table = target
        elif isinstance(target, str) and target.strip():
            table = Table(self, target)
        else:
            reason = "no table was supplied to drop"
            return PartitionTableDropSuggestion(
                False,
                reason=reason,
                property_reports=partition_property_reports(
                    requested, (), {PartitionProperty.TABLE: reason}
                ),
            )
        return PartitionTableDropSuggestion(
            (DropTableStatement(self, table),),
            property_reports=partition_property_reports(requested, requested, {}),
        )


class BigQueryPartitionAddSuggestionMixin:
    """BigQuery has no ADD PARTITION statement."""

    def suggest_partition_add(self, request: PartitionRequest) -> PartitionAddSuggestion:
        """Report that partitions cannot be added explicitly."""
        reason = (
            "BigQuery has no ADD PARTITION statement; a partition exists only "
            "once rows land in it, so the mechanism is DML - INSERT the rows, "
            "which creates the partition implicitly"
        )
        return PartitionAddSuggestion(
            False,
            alternatives=(PartitionFallback.DML,),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {
                    PartitionProperty.TABLE: reason,
                    PartitionProperty.DEFINITIONS: "there is no add to declare definitions in",
                },
            ),
        )


class BigQueryPartitionDropSuggestionMixin:
    """BigQuery has no DROP PARTITION statement."""

    def suggest_partition_drop(self, request: PartitionRequest) -> PartitionDropSuggestion:
        """Report that partitions cannot be dropped explicitly."""
        reason = (
            "BigQuery has no DROP PARTITION statement; a partition is emptied by "
            "deleting the rows it holds, so the mechanism is DML - DELETE the "
            "rows in the partition"
        )
        return PartitionDropSuggestion(
            False,
            alternatives=(PartitionFallback.DML,),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {
                    PartitionProperty.TABLE: reason,
                    PartitionProperty.NAMES: "there is no drop to name partitions in",
                },
            ),
        )


class BigQueryPartitionRetentionSuggestionMixin:
    """BigQuery has no partition-level retention DDL."""

    def suggest_partition_retention(
        self, request: PartitionRequest
    ) -> PartitionRetentionSuggestion:
        """Report that retention is a table-level option, not a partition statement."""
        reason = (
            "BigQuery has no partition-level retention DDL; expiry is a "
            "table-level option - set partition_expiration_days on the table"
        )
        return PartitionRetentionSuggestion(
            False,
            alternatives=(PartitionFallback.TABLE_OPTION,),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {
                    PartitionProperty.STRATEGY: reason,
                    PartitionProperty.CUTOFF: (
                        "there is no partition retention statement to apply a cutoff to"
                    ),
                    PartitionProperty.TABLE: (
                        "there is no partition retention statement to target a table with"
                    ),
                },
            ),
        )


class BigQueryPartitionTableAlterSuggestionMixin:
    """Changing the partitioning scheme requires a table rebuild."""

    def suggest_partition_table_alter(
        self, request: PartitionRequest
    ) -> PartitionTableAlterSuggestion:
        """Report that the scheme cannot be altered in place."""
        reason = (
            "BigQuery cannot change a table's partitioning in place; the table "
            "must be recreated with the new partitioning"
        )
        return PartitionTableAlterSuggestion(
            False,
            alternatives=(PartitionFallback.REBUILD,),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {
                    PartitionProperty.TABLE: reason,
                    PartitionProperty.STRATEGY: (
                        "no in-place statement can apply a new partitioning strategy"
                    ),
                },
            ),
        )


class BigQueryPartitionSplitSuggestionMixin:
    """BigQuery has no SPLIT PARTITION statement."""

    def suggest_partition_split(self, request: PartitionRequest) -> PartitionSplitSuggestion:
        """Report that no partition can be split by DDL."""
        reason = (
            "BigQuery has no SPLIT PARTITION statement; the source rows have to "
            "be written into separate tables per range"
        )
        return PartitionSplitSuggestion(
            False,
            alternatives=(PartitionFallback.WRITE_SEPARATE_TABLES,),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {
                    PartitionProperty.TABLE: reason,
                    PartitionProperty.SOURCE: (
                        "no split statement exists to read a source partition"
                    ),
                    PartitionProperty.TARGET: (
                        "no split statement exists to write target partitions"
                    ),
                },
            ),
        )


class BigQueryPartitionMergeSuggestionMixin:
    """BigQuery has no MERGE PARTITIONS statement."""

    def suggest_partition_merge(self, request: PartitionRequest) -> PartitionMergeSuggestion:
        """Report that no partitions can be merged by DDL."""
        reason = (
            "BigQuery has no MERGE PARTITIONS statement; the rows have to be "
            "rewritten into one partition with CREATE OR REPLACE TABLE"
        )
        return PartitionMergeSuggestion(
            False,
            alternatives=(PartitionFallback.CREATE_OR_REPLACE,),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested, (), {PartitionProperty.STRATEGY: reason}
            ),
        )
