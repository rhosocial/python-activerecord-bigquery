# src/rhosocial/activerecord/backend/impl/bigquery/mixins/snapshot.py
"""BigQuery SNAPSHOT TABLE DDL formatter.

Evidence (fetched 2026-12-26):
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_snapshot_table_statement
"""
from typing import Any, Dict, List, Tuple

from rhosocial.activerecord.backend.expression.objects import Table


class BigQuerySnapshotTableMixin:
    """Formatter for BigQuery CREATE SNAPSHOT TABLE."""

    def _format_snapshot_options(self, options: Dict[str, Any]) -> str:
        if not options:
            return ""
        rendered: List[str] = []
        for name, value in options.items():
            key = str(name)
            if isinstance(value, bool):
                literal = "true" if value else "false"
            elif isinstance(value, str):
                literal = f"'{self.escape_sql_string(value)}'"
            else:
                literal = str(value)
            rendered.append(f"{key} = {literal}")
        return ", ".join(rendered)

    def format_bigquery_create_snapshot_table_statement(self, expr) -> Tuple[str, tuple]:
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
