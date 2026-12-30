# src/rhosocial/activerecord/backend/impl/bigquery/mixins/materialized_view.py
"""BigQuery materialized view formatters.

BigQuery's materialized view DDL diverges from the SQL-standard statement in
ways that must not be papered over — see
:mod:`..expression.statements.materialized_view` for the grammar. Anything the generic
expressions carry that BigQuery cannot express is rejected with
``UnsupportedFeatureError`` instead of being silently dropped.

One entry per kind (§2). The core statements and this backend's four derived
statements are different contracts — the derived ones carry ``OR REPLACE``,
``IF NOT EXISTS``, ``PARTITION BY``, ``CLUSTER BY``, ``OPTIONS(...)`` and
``AS REPLICA OF``, which the core nodes declare no field for — so each kind
names its own entry, ``format_<kind>``, and the two entries over each shared
shape meet in one private helper. A single entry branching on ``isinstance``
to decide which contract it was handed is what the split removes.
"""
from typing import Any, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression.objects import MaterializedView

from ..materialized_view_options import resolve_materialized_view_option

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


class BigQueryMaterializedViewMixin:
    """BigQuery MATERIALIZED VIEW support.

    Must be listed before the core ``ViewMixin`` in ``BigQueryDialect`` so these
    formatters take precedence.
    """

    #: The group's master gate is the probe whose name spells the group.
    __capability_gate__ = True

    def supports_materialized_view(self) -> bool:
        """BigQuery has native materialized views."""
        return True

    def validate_materialized_view_gate(self, expr: Any) -> bool:
        """One check: materialized views are expressible. Returns True or raises."""
        if not self.supports_materialized_view():
            raise UnsupportedFeatureError(self.name, "MATERIALIZED VIEW")
        return True

    def supports_refresh_materialized_view(self) -> bool:
        """BigQuery has no ``REFRESH MATERIALIZED VIEW`` statement.

        Refresh is scheduled through ``OPTIONS(enable_refresh=…,
        refresh_interval_minutes=…)``; use
        ``format_bigquery_alter_materialized_view_set_options_statement`` to
        change it.
        """
        return False

    def supports_materialized_view_options(self) -> bool:
        """BigQuery configures materialized views through ``OPTIONS(...)``."""
        return True

    def supports_materialized_view_replica(self) -> bool:
        """BigQuery can create a replica of a materialized view."""
        return True

    # ------------------------------------------------------------------
    # CREATE MATERIALIZED VIEW
    # ------------------------------------------------------------------

    def format_create_materialized_view_statement(
        self, expr: "CreateMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Format the core ``CREATE MATERIALIZED VIEW`` statement.

        The core node declares no ``OR REPLACE``, ``IF NOT EXISTS``,
        ``PARTITION BY``, ``CLUSTER BY`` or ``OPTIONS(...)`` field, and this
        grammar has no clause for the ones it does declare beyond the view and
        its query — so the clauses it cannot express are refused and the rest
        formats.

        Args:
            expr: The core create statement, carrying the view it acts on.

        Returns:
            Tuple of (SQL string, params tuple) from the defining query.

        Raises:
            TypeError: ``expr.view`` is not a MaterializedView. Another object
                kind would have had its own name formatted as the view's, and the
                statement would still be well-formed SQL.
            UnsupportedFeatureError: for clauses BigQuery does not have.
        """
        self.validate_materialized_view_gate(expr)
        self._require_materialized_view(expr, "CreateMaterializedViewStatement")
        self._reject_unsupported_clauses(expr, "CREATE MATERIALIZED VIEW")
        # The core node declares no OR REPLACE / IF NOT EXISTS / PARTITION BY /
        # CLUSTER BY / OPTIONS field: its grammar has no such clause, so the
        # helper is told the answers instead of asking an object that does not
        # carry them.
        return self._create_materialized_view_sql(expr)

    def format_bigquery_create_materialized_view_statement(
        self, expr: "BigQueryCreateMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Format ``CREATE [OR REPLACE] MATERIALIZED VIEW [IF NOT EXISTS]``.

        Args:
            expr: The BigQuery create statement, whose own fields add
                ``OR REPLACE``, ``IF NOT EXISTS``, ``PARTITION BY``,
                ``CLUSTER BY`` and ``OPTIONS(...)`` to the shared shape.

        Returns:
            Tuple of (SQL string, params tuple) from the defining query.

        Raises:
            TypeError: ``expr.view`` is not a MaterializedView.
            UnsupportedFeatureError: for the generic clauses BigQuery does not
                have.
        """
        self.validate_materialized_view_gate(expr)
        self._require_materialized_view(
            expr, "BigQueryCreateMaterializedViewStatement"
        )
        self._reject_unsupported_clauses(expr, "CREATE MATERIALIZED VIEW")
        return self._create_materialized_view_sql(
            expr,
            or_replace=expr.or_replace,
            if_not_exists=expr.if_not_exists,
            partition_by=expr.partition_by,
            cluster_by=expr.cluster_by,
            options=expr.options,
        )

    # ------------------------------------------------------------------
    # DROP MATERIALIZED VIEW
    # ------------------------------------------------------------------

    def format_drop_materialized_view_statement(
        self, expr: "DropMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Format the core ``DROP MATERIALIZED VIEW [IF EXISTS]`` statement.

        Args:
            expr: The core drop statement, carrying the view.

        Raises:
            TypeError: ``expr.view`` is not a MaterializedView.
            UnsupportedFeatureError: BigQuery has no ``CASCADE`` or
                ``RESTRICT`` here.
        """
        self.validate_materialized_view_gate(expr)
        self._require_materialized_view(expr, "DropMaterializedViewStatement")
        return self._drop_materialized_view_sql(expr)

    def format_bigquery_drop_materialized_view_statement(
        self, expr: "BigQueryDropMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Format ``DROP MATERIALIZED VIEW [IF EXISTS]``.

        The BigQuery node refuses ``CASCADE`` and ``RESTRICT`` at construction,
        so this entry sees neither; the refusal is stated once, where the
        caller writes it, rather than twice.

        Args:
            expr: The BigQuery drop statement, carrying the view.

        Raises:
            TypeError: ``expr.view`` is not a MaterializedView.
            UnsupportedFeatureError: either qualifier reached the node anyway.
        """
        self.validate_materialized_view_gate(expr)
        self._require_materialized_view(
            expr, "BigQueryDropMaterializedViewStatement"
        )
        return self._drop_materialized_view_sql(expr)

    # ------------------------------------------------------------------
    # ALTER MATERIALIZED VIEW ... SET OPTIONS
    # ------------------------------------------------------------------

    def format_bigquery_alter_materialized_view_set_options_statement(
        self, expr: "BigQueryAlterMaterializedViewSetOptionsStatement"
    ) -> Tuple[str, tuple]:
        """Format ``ALTER MATERIALIZED VIEW [IF EXISTS] ... SET OPTIONS(...)``.

        Raises:
            TypeError: ``expr.view`` is not a MaterializedView.
        """
        self.validate_materialized_view_gate(expr)
        self._require_materialized_view(
            expr, "BigQueryAlterMaterializedViewSetOptionsStatement"
        )
        parts = ["ALTER MATERIALIZED VIEW"]
        if expr.if_exists:
            parts.append("IF EXISTS")
        parts.append(self._materialized_view_name_sql(expr))
        options = self._format_materialized_view_options(expr.options)
        parts.append(f"SET OPTIONS({options})")
        return " ".join(parts), ()

    # ------------------------------------------------------------------
    # CREATE MATERIALIZED VIEW ... AS REPLICA OF
    # ------------------------------------------------------------------

    def format_bigquery_create_materialized_view_replica_statement(
        self, expr: "BigQueryCreateMaterializedViewReplicaStatement"
    ) -> Tuple[str, tuple]:
        """Format ``CREATE MATERIALIZED VIEW replica ... AS REPLICA OF source``.

        Two objects, checked separately: a replica usually lives in a different
        dataset from the view it mirrors, so the two are chosen independently
        and either could be the wrong kind.

        Raises:
            TypeError: ``expr.replica`` or ``expr.source_view`` is not a
                MaterializedView.
        """
        self.validate_materialized_view_gate(expr)
        for label, candidate in (
            ("replica", expr.replica),
            ("source_view", expr.source_view),
        ):
            if not isinstance(candidate, MaterializedView):
                raise TypeError(
                    f"BigQueryCreateMaterializedViewReplicaStatement.{label} must "
                    f"be a MaterializedView, got {type(candidate).__name__}"
                )
        replica_sql, _ = expr.replica.to_sql()
        source_sql, _ = expr.source_view.to_sql()
        parts = ["CREATE MATERIALIZED VIEW", replica_sql]
        interval = expr.replication_interval_seconds
        if interval is not None:
            parts.append(
                "OPTIONS(replication_interval_seconds = " f"{int(interval)})"
            )
        parts.append(f"AS REPLICA OF {source_sql}")
        return " ".join(parts), ()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _create_materialized_view_sql(
        self,
        expr: "CreateMaterializedViewStatement | BigQueryCreateMaterializedViewStatement",
        *,
        or_replace: bool = False,
        if_not_exists: bool = False,
        partition_by: Any = None,
        cluster_by: Any = None,
        options: Any = None,
    ) -> Tuple[str, tuple]:
        """The CREATE statement both kinds share, clause by clause.

        Everything up to and including the name is common; the clauses after it
        are the ones only some nodes declare, so each entry passes its own
        fields and the core entry passes the constants its grammar has. Reading
        them off ``expr`` instead would be a probe of an attribute that exists on
        one node and not the other (§1, §11.2).
        """
        parts = ["CREATE"]
        if or_replace:
            parts.append("OR REPLACE")
        parts.append("MATERIALIZED VIEW")
        if if_not_exists:
            parts.append("IF NOT EXISTS")
        parts.append(self._materialized_view_name_sql(expr))

        if partition_by:
            parts.append(f"PARTITION BY {partition_by}")
        if cluster_by:
            cols = ", ".join(str(column) for column in cluster_by)
            parts.append(f"CLUSTER BY {cols}")
        formatted_options = self._format_materialized_view_options(options)
        if formatted_options:
            parts.append(f"OPTIONS({formatted_options})")

        query_sql, query_params = self._materialized_view_query_sql(expr)
        parts.append(f"AS {query_sql}")
        return " ".join(parts), query_params

    def _drop_materialized_view_sql(
        self,
        expr: "DropMaterializedViewStatement | BigQueryDropMaterializedViewStatement",
    ) -> Tuple[str, tuple]:
        """The DROP statement both kinds share.

        BigQuery's grammar has neither qualifier, so a node that carries one is
        refused rather than formatted. The BigQuery node refuses both at
        construction; the core node can still arrive carrying them, and this is
        where that is answered.
        """
        if expr.cascade:
            raise UnsupportedFeatureError(self.name, "DROP MATERIALIZED VIEW CASCADE")
        if expr.restrict:
            raise UnsupportedFeatureError(self.name, "DROP MATERIALIZED VIEW RESTRICT")
        parts = ["DROP MATERIALIZED VIEW"]
        if expr.if_exists:
            parts.append("IF EXISTS")
        parts.append(self._materialized_view_name_sql(expr))
        return " ".join(parts), ()

    @staticmethod
    def _require_materialized_view(expr: Any, statement: str) -> None:
        """Refuse a statement whose target is not a materialized view.

        Every one of these entries is reached by name -- a view's
        ``format_method`` says which entry formats it -- so nothing about the
        dispatch tells them whether the object they were handed is the kind the
        statement acts on. Left unchecked, ``CreateMaterializedViewStatement``
        given a ``Table`` formats ``CREATE MATERIALIZED VIEW`orders` ...``: the
        object's own ``format_table_object`` produces valid SQL, so the result
        is a well-formed statement about the wrong object and nothing says so.

        The check lives here, where the four statements meet, rather than
        repeated in each. The message names the statement, because which of the
        four refused is what tells a caller where the wrong object came from.
        """
        if not isinstance(expr.view, MaterializedView):
            raise TypeError(
                f"{statement}.view must be a MaterializedView, "
                f"got {type(expr.view).__name__}"
            )

    def _materialized_view_name_sql(self, expr: Any) -> str:
        """The one place a materialized view's own name becomes SQL.

        The statement holds the object, and the object formats itself through
        ``format_materialized_view_object``. ``CREATE``, ``DROP`` and
        ``ALTER ... SET OPTIONS`` all read that one object, so a qualified form
        cannot reach one statement and miss the next.
        """
        name_sql, _params = expr.view.to_sql()
        return name_sql

    def _reject_unsupported_clauses(
        self, expr: "CreateMaterializedViewStatement", feature: str
    ) -> None:
        """Reject generic-expression clauses BigQuery cannot express."""
        if expr.column_aliases:
            raise UnsupportedFeatureError(
                self.name,
                f"{feature} COLUMN ALIASES",
                "BigQuery materialized views take their column names from the query.",
            )
        if expr.tablespace:
            raise UnsupportedFeatureError(self.name, f"{feature} TABLESPACE")
        if expr.storage_options:
            raise UnsupportedFeatureError(
                self.name,
                f"{feature} STORAGE PARAMETERS",
                "BigQuery configures materialized views through OPTIONS(...).",
            )
        if expr.with_data:
            raise UnsupportedFeatureError(
                self.name,
                f"{feature} WITH DATA",
                "BigQuery populates the view at creation time and has no WITH DATA clause.",
            )
        if expr.no_data:
            raise UnsupportedFeatureError(
                self.name,
                f"{feature} WITH NO DATA",
                "BigQuery populates the view at creation time.",
            )

    def _materialized_view_query_sql(
        self, expr: "CreateMaterializedViewStatement"
    ) -> Tuple[str, tuple]:
        """Return the defining query SQL, accepting an expression or raw SQL."""
        query = expr.query
        if query is None:
            raise ValueError("CREATE MATERIALIZED VIEW requires a defining query")
        if isinstance(query, str):
            return query, ()
        return query.to_sql()

    def _format_materialized_view_options(self, options: Any) -> str:
        """Format ``OPTIONS(...)`` entries using documented option names."""
        if not options:
            return ""
        formatted = []
        for name, value in options.items():
            option = resolve_materialized_view_option(name)
            key = option.value if option is not None else str(name)
            if isinstance(value, bool):
                literal = "true" if value else "false"
            elif isinstance(value, str):
                # escape_sql_string escapes the body; the quotes are ours.
                literal = f"'{self.escape_sql_string(value)}'"
            else:
                literal = str(value)
            formatted.append(f"{key} = {literal}")
        return ", ".join(formatted)
