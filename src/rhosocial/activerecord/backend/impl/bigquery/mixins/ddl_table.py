# src/rhosocial/activerecord/backend/impl/bigquery/mixins/ddl_table.py
"""BigQuery's table-DDL domain.

This module owns the table half of the DDL surface: the CREATE TABLE header
qualifiers and formatter, the ALTER TABLE column/modifier probes, and the DROP
TABLE qualifiers. Two things were folded into it during the dialect refactor:

* the CREATE/ALTER/DROP table members used to live in ``capabilities.py``, a
  catch-all that resolved to ``bigquery:capabilities`` instead of naming a
  domain;
* the four ALTER TABLE probes used to be declared on ``BigQueryDialect`` itself,
  which resolved them to ``bigquery:dialect`` -- the composition skeleton, not a
  capability domain. A member declared on the dialect class cannot say which
  domain answers it, so it is answered here, on the domain module, and read off
  the composed instance exactly as before.

The module leaf is spelled as core spells the domain (``ddl_table``), so the
generic and the proprietary group names agree.
"""
from typing import Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.statements import (
        CreateTableStatement,
    )


class BigQueryTableMixin:
    """BigQuery's table-DDL answers and spelling."""

    #: A container: the CREATE/ALTER/DROP table members answer many independent
    #: questions and share one formatter, so there is no group-level gate.
    __capability_kind__ = "container"

    def supports_table_comment(self) -> bool:
        """Whether an inline table comment is supported.

        BigQuery has no ``COMMENT`` keyword; a table comment is carried by the
        table's ``OPTIONS(description='...')`` clause.
        """
        return True

    def format_table_comment(self, expr: str) -> Tuple[str, tuple]:
        """Format a table comment as ``OPTIONS(description='...')``.

        The generic ``TableMixin.format_table_comment_clause`` adds the leading
        space and appends the fragment after the column list.
        """
        escaped = self.escape_sql_string(expr)
        return f"OPTIONS(description='{escaped}')", ()

    def supports_create_table_like(self) -> bool:
        """BigQuery supports CREATE TABLE ... LIKE (metadata copy)."""
        return True

    def supports_create_table_clone(self) -> bool:
        """BigQuery supports CREATE TABLE ... CLONE / COPY."""
        return True

    def supports_with_data_clause(self) -> bool:
        """Whether the ``WITH [NO] DATA`` population clause exists anywhere.

        ``False`` for all three consumers core's formatters consult:

        * ``CREATE TABLE ... AS query_statement`` -- the CREATE TABLE grammar
          ends at ``[ AS query_statement ]``;
        * ``CREATE MATERIALIZED VIEW ... AS query_expression`` -- the view is
          populated at creation time and the MV grammar has no such clause;
        * ``REFRESH MATERIALIZED VIEW`` -- not a BigQuery statement at all
          (refresh is an ``OPTIONS(enable_refresh=...)`` concern), so the
          statement gate answers first.

        Neither page contains the strings "WITH DATA" or "WITH NO DATA".
        Declared here because core's CTAS formatter now consults the probe, so
        an explicit request is refused by name instead of emitting
        server-rejected SQL.

        References (fetched 2026-10-08):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_table_statement
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_materialized_view_statement
        """
        return False

    def supports_create_or_replace_table(self) -> bool:
        """BigQuery supports CREATE OR REPLACE TABLE."""
        return True

    def supports_if_not_exists_table(self) -> bool:
        """Whether ``CREATE TABLE IF NOT EXISTS`` is supported.

        ``True``: the documented grammar is
        ``CREATE [ OR REPLACE ] [ TEMP | TEMPORARY ] TABLE [ IF NOT EXISTS ]
        table_name ...``, and ``IF NOT EXISTS`` cannot appear together with
        ``OR REPLACE``. This replaces core's inherited ``False``.

        Reference (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_table_statement
        """
        return True

    def format_create_table_statement(self, expr: "CreateTableStatement") -> Tuple[str, tuple]:
        """Format ``CREATE TABLE``, refusing the mutually exclusive header pair.

        ``OR REPLACE`` arrives as ``expr.table_options.or_replace``; BigQuery's
        grammar forbids combining it with ``expr.if_not_exists``. Core checks
        each flag on its own, so the pair has to be refused here.

        Raises:
            ValueError: when both ``or_replace`` and ``if_not_exists`` are set.
        """
        table_options = expr.table_options
        if expr.if_not_exists and table_options is not None and table_options.or_replace:
            raise ValueError(
                "BigQuery rejects OR REPLACE together with IF NOT EXISTS"
            )
        return super().format_create_table_statement(expr)

    def supports_rename_table(self) -> bool:
        """Whether ``ALTER TABLE ... RENAME TO`` is supported.

        ``True``: the documented grammar is
        ``ALTER TABLE [ IF EXISTS ] table_name RENAME TO new_table_name``.
        The destination is a bare table name and stays in the source table's
        dataset; BigQuery does not move a table between datasets with this
        statement.  The operation rewrites the table's metadata only, so it
        does not update views or materialized views that reference the table.

        Reference (fetched 2026-12-05):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#alter_table_rename_statement
        """
        return True

    def supports_rename_column(self) -> bool:
        """Whether ``ALTER TABLE ... RENAME COLUMN`` is supported.

        ``True``: the documented grammar is
        ``ALTER TABLE [ IF EXISTS ] table_name RENAME COLUMN [ IF EXISTS ]
        column_name TO new_column_name [, ...]``. Several renames may appear
        in one statement, but a rename cannot be combined with another
        ``ALTER TABLE`` action. That is also why the framework emits one action
        per statement and refuses a multi-action statement, though here it
        refuses for the framework's reason (each action needs its own plan
        entry) rather than GoogleSQL's.

        Availability: preview on 2022-08-19, generally available on
        2023-02-21, per the BigQuery release-notes archive.

        Declared ahead of core's ``AlterTableMixin`` default of ``True``, so the
        answer and its evidence stay this dialect's.

        References (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#alter_table_rename_column_statement
        https://cloud.google.com/bigquery/docs/release-notes-archive
        """
        return True

    def supports_add_column_if_not_exists(self) -> bool:
        """Whether ``ALTER TABLE ADD COLUMN IF NOT EXISTS`` is supported.

        ``True``: the documented grammar is
        ``ALTER TABLE table_name ADD COLUMN [ IF NOT EXISTS ] column [, ...]``.
        The qualifier is this backend's, not a core default.

        Reference (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#alter_table_add_column_statement
        """
        return True

    def supports_drop_column_if_exists(self) -> bool:
        """Whether ``ALTER TABLE DROP COLUMN IF EXISTS`` is supported.

        ``True``: the documented grammar is
        ``ALTER TABLE table_name DROP COLUMN [ IF EXISTS ] column_name [, ...]``.

        Reference (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#alter_table_drop_column_statement
        """
        return True

    def supports_if_exists_table(self) -> bool:
        """Whether ``DROP TABLE IF EXISTS`` is supported.

        ``True``: the documented grammar is
        ``DROP TABLE [ IF EXISTS ] table_name``.

        Reference (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_table_statement
        """
        return True

    def supports_drop_table_cascade(self) -> bool:
        """BigQuery does not support CASCADE for DROP TABLE."""
        return False

    def supports_drop_table_restrict(self) -> bool:
        """BigQuery does not support RESTRICT for DROP TABLE."""
        return False

    # -- the ALTER TABLE modifiers core's CREATE TABLE diff consults ---------

    def supports_alter_column_type(self) -> bool:
        """BigQuery cannot change a column type in place."""
        return False

    def supports_alter_column_default(self) -> bool:
        """GoogleSQL supports ``ALTER COLUMN ... SET/DROP DEFAULT``."""
        return True

    def supports_alter_column_nullability(self) -> bool:
        """GoogleSQL supports ``ALTER COLUMN ... SET/DROP NOT NULL``."""
        return True

    def supports_alter_table_index_actions(self) -> bool:
        """BigQuery has no ALTER TABLE ADD/DROP INDEX."""
        return False


__all__ = ["BigQueryTableMixin"]
