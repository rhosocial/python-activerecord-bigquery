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
alternative mechanisms BigQuery does offer (DML against the partition, a
table-level expiration option, or a table rebuild), and every answer reports,
per property the request asked about, whether it was honoured. A property the
caller never asked about is never reported.
"""

from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.suggestion import PartitionRequest
from rhosocial.activerecord.backend.suggestion.definitions import (
    PartitionAddSuggestion,
    PartitionBuildSuggestion,
    PartitionDropSuggestion,
    PartitionMergeSuggestion,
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
        ``keys`` are the clustering columns; the partitioning strategy carried
        by ``request.strategy`` is rendered from the definition, not from a
        separate plan field.
        """
        from ..expression.query_parts.partition import BigQueryTablePartitionByClause

        requested = request.requested
        definitions = request.definitions
        cluster_by = request.keys or None
        partition_expression = definitions[0] if definitions else None
        if partition_expression is None and not cluster_by:
            reasons = {
                "strategy": "no partitioning declaration was supplied to build from",
                "keys": "no clustering keys were supplied",
                "definitions": "no partition expression was supplied",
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
            honoured.extend(("strategy", "definitions"))
        else:
            reasons["strategy"] = "clustering only; no partition expression was supplied"
            reasons["definitions"] = "no partition expression was supplied"
        if cluster_by:
            honoured.append("keys")
        else:
            reasons["keys"] = "no clustering keys were supplied"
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
                property_reports=partition_property_reports(requested, (), {"table": reason}),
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
            "BigQuery has no ADD PARTITION statement; partitions are created "
            "implicitly when rows are written"
        )
        return PartitionAddSuggestion(
            False,
            alternatives=("INSERT the rows (partitions are created implicitly)",),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {"table": reason, "definitions": "there is no add to declare definitions in"},
            ),
        )


class BigQueryPartitionDropSuggestionMixin:
    """BigQuery has no DROP PARTITION statement."""

    def suggest_partition_drop(self, request: PartitionRequest) -> PartitionDropSuggestion:
        """Report that partitions cannot be dropped explicitly."""
        reason = (
            "BigQuery has no DROP PARTITION statement; a partition is emptied by "
            "deleting the rows it holds"
        )
        return PartitionDropSuggestion(
            False,
            alternatives=("DELETE the rows in the partition",),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {"table": reason, "names": "there is no drop to name partitions in"},
            ),
        )


class BigQueryPartitionRetentionSuggestionMixin:
    """BigQuery has no partition-level retention DDL."""

    def suggest_partition_retention(
        self, request: PartitionRequest
    ) -> PartitionRetentionSuggestion:
        """Report that retention is a table-level option, not a partition statement."""
        reason = (
            "BigQuery has no partition-level retention DDL; expiry is set through "
            "the table-level partition_expiration_days option"
        )
        return PartitionRetentionSuggestion(
            False,
            alternatives=("set the table-level partition_expiration_days option",),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {
                    "strategy": reason,
                    "cutoff": "there is no partition retention statement to apply a cutoff to",
                    "table": "there is no partition retention statement to target a table with",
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
            "must be recreated with the new declaration"
        )
        return PartitionTableAlterSuggestion(
            False,
            alternatives=("recreate the table with the new partitioning",),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {
                    "table": reason,
                    "strategy": "no in-place statement can apply a new partitioning strategy",
                },
            ),
        )


class BigQueryPartitionSplitSuggestionMixin:
    """BigQuery has no SPLIT PARTITION statement."""

    def suggest_partition_split(self, request: PartitionRequest) -> PartitionSplitSuggestion:
        """Report that no partition can be split by DDL."""
        reason = "BigQuery has no SPLIT PARTITION statement"
        return PartitionSplitSuggestion(
            False,
            alternatives=("write the source rows into separate tables per range",),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested,
                (),
                {
                    "table": reason,
                    "source": "no split statement exists to read a source partition",
                    "target": "no split statement exists to write target partitions",
                },
            ),
        )


class BigQueryPartitionMergeSuggestionMixin:
    """BigQuery has no MERGE PARTITIONS statement."""

    def suggest_partition_merge(self, request: PartitionRequest) -> PartitionMergeSuggestion:
        """Report that no partitions can be merged by DDL."""
        reason = "BigQuery has no MERGE PARTITIONS statement"
        return PartitionMergeSuggestion(
            False,
            alternatives=("rewrite the rows into one partition with CREATE OR REPLACE TABLE",),
            reason=reason,
            property_reports=partition_property_reports(
                request.requested, (), {"strategy": reason}
            ),
        )
