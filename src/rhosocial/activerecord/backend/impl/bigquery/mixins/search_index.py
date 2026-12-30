# src/rhosocial/activerecord/backend/impl/bigquery/mixins/search_index.py
"""BigQuery SEARCH INDEX DDL formatters.

BigQuery's index DDL is a separate family from the plain ``CREATE INDEX`` /
``DROP INDEX`` grammar.  This mixin formats the SEARCH INDEX statements
modelled by :mod:`..expression.statements.search_index`.

Evidence (fetched 2026-12-26):
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_search_index_statement
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_search_index_statement
"""
from typing import Any, Dict, List, Tuple

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression.objects import Index, Table

from ..expression.statements.search_index import (
    BigQueryCreateSearchIndexStatement,
    BigQueryDropSearchIndexStatement,
    BigQuerySearchIndexColumn,
)


class BigQuerySearchIndexMixin:
    """Formatters for BigQuery SEARCH INDEX DDL."""

    #: The group's master gate is the probe whose name spells the group.
    __capability_gate__ = True

    def supports_search_index(self) -> bool:
        """BigQuery has native SEARCH INDEX statements."""
        return True

    def validate_search_index_gate(self, expr: Any) -> bool:
        """One check: search indexes are expressible. Returns True or raises."""
        if not self.supports_search_index():
            raise UnsupportedFeatureError(self.name, "SEARCH INDEX")
        return True

    def _format_search_index_options(self, options: Dict[str, Any]) -> str:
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

    def _format_search_index_column_spec(self, column: Any) -> str:
        if isinstance(column, BigQuerySearchIndexColumn):
            name_sql = self.format_identifier(column.column_name)
            if column.options:
                return f"{name_sql} OPTIONS({self._format_search_index_options(column.options)})"
            return name_sql
        if isinstance(column, str):
            if not column.strip():
                raise ValueError("search index column name must not be empty")
            return self.format_identifier(column)
        raise TypeError(
            f"search index column must be a str or BigQuerySearchIndexColumn, got {type(column).__name__}"
        )


    def format_bigquery_create_search_index_statement(
        self, expr: "BigQueryCreateSearchIndexStatement"
    ) -> Tuple[str, tuple]:
        self.validate_search_index_gate(expr)
        if not isinstance(expr.index, Index):
            raise TypeError(
                f"BigQueryCreateSearchIndexStatement.index must be an Index, got {type(expr.index).__name__}"
            )
        if not isinstance(expr.table, Table):
            raise TypeError(
                f"BigQueryCreateSearchIndexStatement.table must be a Table, got {type(expr.table).__name__}"
            )

        index_sql, _ = expr.index.to_sql()
        table_sql, _ = expr.table.to_sql()
        parts = ["CREATE SEARCH INDEX"]
        if expr.if_not_exists:
            parts.append("IF NOT EXISTS")
        parts.extend([index_sql, "ON", table_sql])

        if expr.all_columns:
            column_part = "ALL COLUMNS"
            if expr.all_columns_options:
                opts = ", ".join(self._format_search_index_column_spec(c) for c in expr.all_columns_options)
                column_part = f"ALL COLUMNS WITH COLUMN OPTIONS({opts})"
            parts.append(f"({column_part})")
        else:
            cols = ", ".join(self._format_search_index_column_spec(c) for c in expr.columns)
            parts.append(f"({cols})")

        if expr.options:
            parts.append(f"OPTIONS({self._format_search_index_options(expr.options)})")
        return " ".join(parts), ()

    def format_bigquery_drop_search_index_statement(
        self, expr: "BigQueryDropSearchIndexStatement"
    ) -> Tuple[str, tuple]:
        self.validate_search_index_gate(expr)
        if not isinstance(expr.index, Index):
            raise TypeError(
                f"BigQueryDropSearchIndexStatement.index must be an Index, got {type(expr.index).__name__}"
            )
        if not isinstance(expr.table, Table):
            raise TypeError(
                f"BigQueryDropSearchIndexStatement.table must be a Table, got {type(expr.table).__name__}"
            )
        index_sql, _ = expr.index.to_sql()
        table_sql, _ = expr.table.to_sql()
        parts = ["DROP SEARCH INDEX"]
        if expr.if_exists:
            parts.append("IF EXISTS")
        parts.extend([index_sql, "ON", table_sql])
        return " ".join(parts), ()


__all__ = ["BigQuerySearchIndexMixin"]
