# src/rhosocial/activerecord/backend/impl/bigquery/mixins/snapshot.py
"""BigQuery SNAPSHOT TABLE DDL formatter.

Evidence (fetched 2026-12-26):
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_snapshot_table_statement
"""
from typing import Any, Dict, List, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression.objects import Table

if TYPE_CHECKING:  # pragma: no cover
    from ..expression.statements.snapshot import (
        BigQueryCreateSnapshotTableStatement,
    )


class BigQuerySnapshotTableMixin:
    """Formatter for BigQuery CREATE SNAPSHOT TABLE."""

    #: The group's master gate is the probe whose name spells the group.
    __capability_gate__ = True

    def supports_snapshot(self) -> bool:
        """BigQuery can create a snapshot of a table."""
        return True

    def validate_snapshot_gate(self, expr: Any) -> bool:
        """One check: snapshot tables are expressible. Returns True or raises."""
        if not self.supports_snapshot():
            raise UnsupportedFeatureError(self.name, "CREATE SNAPSHOT TABLE")
        return True

    def _format_snapshot_options(self, options: Dict[str, Any]) -> str:
        if not options:
            return ""
        formatted: List[str] = []
        for name, value in options.items():
            key = str(name)
            if isinstance(value, bool):
                literal = "true" if value else "false"
            elif isinstance(value, str):
                literal = f"'{self.escape_sql_string(value)}'"
            else:
                literal = str(value)
            formatted.append(f"{key} = {literal}")
        return ", ".join(formatted)

    def format_bigquery_create_snapshot_table_statement(
        self, expr: "BigQueryCreateSnapshotTableStatement"
    ) -> Tuple[str, tuple]:
        self.validate_snapshot_gate(expr)
        if not isinstance(expr.snapshot, Table):
            raise TypeError(
                f"BigQueryCreateSnapshotTableStatement.snapshot must be a Table, got {type(expr.snapshot).__name__}"
            )
        if not isinstance(expr.source, Table):
            raise TypeError(
                f"BigQueryCreateSnapshotTableStatement.source must be a Table, got {type(expr.source).__name__}"
            )
        snapshot_sql, _ = expr.snapshot.to_sql()
        source_sql, _ = expr.source.to_sql()
        parts = ["CREATE SNAPSHOT TABLE"]
        if expr.if_not_exists:
            parts.append("IF NOT EXISTS")
        parts.extend([snapshot_sql, "CLONE", source_sql])
        if expr.as_of:
            parts.append(f"FOR SYSTEM_TIME AS OF {expr.as_of}")
        if expr.options:
            parts.append(f"OPTIONS({self._format_snapshot_options(expr.options)})")
        return " ".join(parts), ()


__all__ = ["BigQuerySnapshotTableMixin"]
