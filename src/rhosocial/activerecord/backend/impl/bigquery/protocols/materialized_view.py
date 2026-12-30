# src/rhosocial/activerecord/backend/impl/bigquery/protocols/materialized_view.py
"""BigQuery MATERIALIZED VIEW protocol."""

from typing import Protocol, runtime_checkable, Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.statements import (
        CreateMaterializedViewStatement,
        DropMaterializedViewStatement,
    )

    from ..expression.statements.materialized_view import (
        BigQueryAlterMaterializedViewSetOptionsStatement,
        BigQueryCreateMaterializedViewReplicaStatement,
        BigQueryCreateMaterializedViewStatement,
        BigQueryDropMaterializedViewStatement,
    )


@runtime_checkable
class BigQueryMaterializedViewSupport(Protocol):
    """BigQuery MATERIALIZED VIEW support.

    GoogleSQL syntax::

        CREATE [ OR REPLACE ] MATERIALIZED VIEW [ IF NOT EXISTS ] mv_name
            [PARTITION BY partition_expression]
            [CLUSTER BY clustering_column_list]
            [OPTIONS(materialized_view_option_list)]
            AS query_expression

        ALTER MATERIALIZED VIEW [IF EXISTS] mv_name SET OPTIONS(...)
        DROP MATERIALIZED VIEW [IF EXISTS] mv_name
        CREATE MATERIALIZED VIEW replica [OPTIONS(...)] AS REPLICA OF source

    There is no ``REFRESH MATERIALIZED VIEW`` statement: refresh is scheduled
    through ``OPTIONS(enable_refresh=…, refresh_interval_minutes=…)``.

    Every ``mv_name`` above is a
    :class:`~rhosocial.activerecord.backend.expression.objects.MaterializedView`
    -- dataset and, optionally, project in the object's fixed slots -- so all
    four statements format their target through the shared qualified-name
    formatter.

    One entry per kind, ``format_<kind>`` (§2, §3): the two core statements
    this dialect formats, and the four kinds this backend defines. The core
    ``CreateMaterializedViewStatement`` / ``DropMaterializedViewStatement``
    keep core's entry names; the BigQuery-named kinds carry the backend name at
    the head of theirs, exactly as their kinds do.
    """

    def supports_materialized_view(self) -> bool:
        """BigQuery has native materialized views."""
        ...

    def supports_refresh_materialized_view(self) -> bool:
        """Always ``False``: refresh is option-driven, not a statement."""
        ...

    def supports_materialized_view_options(self) -> bool:
        """Whether ``OPTIONS(...)`` configuration is supported."""
        ...

    def supports_materialized_view_replica(self) -> bool:
        """Whether ``CREATE MATERIALIZED VIEW ... AS REPLICA OF`` is supported."""
        ...

    def format_create_materialized_view_statement(
        self, expr: "CreateMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Format the core ``CREATE MATERIALIZED VIEW`` statement."""
        ...

    def format_drop_materialized_view_statement(
        self, expr: "DropMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Format the core ``DROP MATERIALIZED VIEW`` statement."""
        ...

    def format_bigquery_create_materialized_view_statement(
        self, expr: "BigQueryCreateMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Format ``CREATE [OR REPLACE] MATERIALIZED VIEW [IF NOT EXISTS]``."""
        ...

    def format_bigquery_drop_materialized_view_statement(
        self, expr: "BigQueryDropMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Format ``DROP MATERIALIZED VIEW [IF EXISTS]``."""
        ...

    def format_bigquery_alter_materialized_view_set_options_statement(
        self, expr: "BigQueryAlterMaterializedViewSetOptionsStatement"
    ) -> Tuple[str, tuple]:
        """Format ``ALTER MATERIALIZED VIEW [IF EXISTS] ... SET OPTIONS(...)``."""
        ...

    def format_bigquery_create_materialized_view_replica_statement(
        self, expr: "BigQueryCreateMaterializedViewReplicaStatement"
    ) -> Tuple[str, tuple]:
        """Format ``CREATE MATERIALIZED VIEW replica ... AS REPLICA OF source``."""
        ...
