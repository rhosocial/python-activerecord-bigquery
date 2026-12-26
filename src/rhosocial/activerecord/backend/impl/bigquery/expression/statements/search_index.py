# src/rhosocial/activerecord/backend/impl/bigquery/expression/statements/search_index.py
"""BigQuery SEARCH INDEX DDL expressions.

GoogleSQL syntax (BigQuery Standard SQL DDL reference)::

    CREATE SEARCH INDEX [ IF NOT EXISTS ] index_name
    ON table_name
    ( { ALL COLUMNS [ WITH COLUMN OPTIONS ( column [, ...] ) ]
        | column [, ... ] } )
    [ OPTIONS ( index_option_list ) ]

    column := column_name [ OPTIONS ( index_column_option_list ) ]

    DROP SEARCH INDEX [ IF EXISTS ] index_name ON table_name

Notes:
    * SEARCH INDEX is a distinct statement family from the plain
      ``CREATE INDEX`` / ``DROP INDEX`` grammar.  Core's
      ``CreateIndexStatement`` / ``DropIndexStatement`` do not model this
      shape.
    * ``ALTER SEARCH INDEX`` exists (preview) but is not modelled here.
    * The ``AI INDEX`` family is preview and is not modelled here.

Evidence (fetched 2026-12-26):
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_search_index_statement
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_search_index_statement
"""
from typing import Any, Dict, List, Optional, Sequence, TYPE_CHECKING, Tuple, Union

from rhosocial.activerecord.backend.expression.bases.bases import BaseExpression
from rhosocial.activerecord.backend.expression.objects import Index, Table

if TYPE_CHECKING:  # pragma: no cover
    from ...dialect import BigQueryDialect


class BigQuerySearchIndexColumn:
    """A column entry inside a SEARCH INDEX column list.

    Renders as ``column_name`` or ``column_name OPTIONS(...)``.
    """

    def __init__(
        self,
        column_name: str,
        options: Optional[Dict[str, Any]] = None,
    ):
        if not isinstance(column_name, str) or not column_name.strip():
            raise ValueError("column_name must be a non-empty string")
        self.column_name = column_name
        self.options = dict(options) if options else {}


class BigQueryCreateSearchIndexStatement(BaseExpression):
    """``CREATE SEARCH INDEX [IF NOT EXISTS] name ON table (...) [OPTIONS(...)]``."""

    def __init__(
        self,
        dialect: "BigQueryDialect",
        index: Index,
        table: Table,
        *,
        all_columns: bool = False,
        columns: Optional[Sequence[Union[str, BigQuerySearchIndexColumn]]] = None,
        all_columns_options: Optional[Sequence[Union[str, BigQuerySearchIndexColumn]]] = None,
        options: Optional[Dict[str, Any]] = None,
        if_not_exists: bool = False,
    ):
        super().__init__(dialect)
        self.index = index
        self.table = table
        self.all_columns = all_columns
        self.columns = list(columns) if columns is not None else []
        self.all_columns_options = (
            list(all_columns_options) if all_columns_options is not None else []
        )
        self.options = dict(options) if options else {}
        self.if_not_exists = if_not_exists

        if self.all_columns and self.columns:
            raise ValueError("ALL COLUMNS cannot be combined with an explicit column list")
        if not self.all_columns and not self.columns:
            raise ValueError("a search index must target ALL COLUMNS or list at least one column")
        if self.all_columns_options and not self.all_columns:
            raise ValueError("WITH COLUMN OPTIONS requires ALL COLUMNS")

    @property
    def format_method(self) -> str:
        return "format_bigquery_create_search_index_statement"


class BigQueryDropSearchIndexStatement(BaseExpression):
    """``DROP SEARCH INDEX [IF EXISTS] name ON table``."""

    def __init__(
        self,
        dialect: "BigQueryDialect",
        index: Index,
        table: Table,
        *,
        if_exists: bool = False,
    ):
        super().__init__(dialect)
        self.index = index
        self.table = table
        self.if_exists = if_exists

    @property
    def format_method(self) -> str:
        return "format_bigquery_drop_search_index_statement"


__all__ = [
    "BigQuerySearchIndexColumn",
    "BigQueryCreateSearchIndexStatement",
    "BigQueryDropSearchIndexStatement",
]
