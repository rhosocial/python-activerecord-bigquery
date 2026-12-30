# src/rhosocial/activerecord/backend/impl/bigquery/expression/statements/snapshot.py
"""BigQuery SNAPSHOT TABLE DDL expression.

GoogleSQL syntax (BigQuery Standard SQL DDL reference)::

    CREATE SNAPSHOT TABLE [ IF NOT EXISTS ] table_snapshot_name
    CLONE source_table_name
    [ FOR SYSTEM_TIME AS OF time_expression ]
    [ OPTIONS ( snapshot_option_list ) ]

Notes:
    * This is distinct from ``CREATE TABLE ... CLONE ...`` (table clone) and
      from ``CREATE TABLE ... COPY ...``.  The ``SNAPSHOT TABLE`` keyword makes
      this a different statement shape.
    * The source may be a table, a table clone, or another table snapshot.
    * ``time_expression`` is a SQL timestamp expression formatted verbatim (a
      trusted SQL fragment supplied by the caller).

Evidence (fetched 2026-12-26):
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_snapshot_table_statement
"""
from typing import Any, Dict, Optional, TYPE_CHECKING

from rhosocial.activerecord.backend.expression.bases.bases import BaseExpression
from rhosocial.activerecord.backend.expression.objects import Table

if TYPE_CHECKING:  # pragma: no cover
    from ...dialect import BigQueryDialect


class BigQueryCreateSnapshotTableStatement(BaseExpression):
    """``CREATE SNAPSHOT TABLE [IF NOT EXISTS] name CLONE source ...``."""

    def __init__(
        self,
        dialect: "BigQueryDialect",
        snapshot: Table,
        source: Table,
        *,
        as_of: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
        if_not_exists: bool = False,
    ):
        super().__init__(dialect)
        if as_of is not None and not isinstance(as_of, str):
            raise TypeError("as_of must be a SQL string expression or None")
        if as_of is not None and not as_of.strip():
            raise ValueError("as_of must not be an empty string")
        if options is not None and not isinstance(options, dict):
            raise TypeError("options must be a dict when provided")
        self.snapshot = snapshot
        self.source = source
        self.as_of = as_of
        self.options = dict(options) if options else {}
        self.if_not_exists = if_not_exists

    @property
    def format_method(self) -> str:
        return "format_bigquery_create_snapshot_table_statement"


__all__ = ["BigQueryCreateSnapshotTableStatement"]
