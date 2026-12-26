# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_ddl_namespace_surface.py
"""Migration-facing DDL namespace smoke tests.

These tests verify that BigQuery's migration DDL surface exports the base and
BQ-specific statements that are actually supported, and that representative
statements construct and render through the BigQuery dialect.
"""

from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import ColumnDefinition
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.expression.ddl import (
    AddColumnAction,
    AlterColumnAction,
    AlterTableStatement,
    BigQueryAlterTableSetOptionsStatement,
    BigQueryCreateTableStatement,
    ColumnAlterOperation,
    CreateTableCloneStatement,
    CreateTableLikeStatement,
    DropColumnAction,
    RenameColumnAction,
    RenameTableAction,
)


def test_bigquery_ddl_namespace_exports_supported_alter_actions():
    d = BigQueryDialect()
    t = Table(dialect=d, name="users")

    sql, params = AlterTableStatement(
        d, t, AddColumnAction(d, ColumnDefinition(d, "age", IntegerType(d)))
    ).to_sql()
    assert sql == "ALTER TABLE `users` ADD COLUMN `age` INT64"
    assert params == ()

    sql, params = AlterTableStatement(d, t, DropColumnAction(d, "age")).to_sql()
    assert sql == "ALTER TABLE `users` DROP COLUMN `age`"
    assert params == ()

    sql, params = AlterTableStatement(d, t, RenameColumnAction(d, "age", "years")).to_sql()
    assert sql == "ALTER TABLE `users` RENAME COLUMN `age` TO `years`"
    assert params == ()

    sql, params = AlterTableStatement(
        d, t, AlterColumnAction(d, "name", ColumnAlterOperation.SET_DEFAULT, new_value="x")
    ).to_sql()
    assert sql == "ALTER TABLE `users` ALTER COLUMN `name` SET DEFAULT 'x'"
    assert params == ()

    sql, params = AlterTableStatement(
        d, t, AlterColumnAction(d, "name", ColumnAlterOperation.DROP_NOT_NULL)
    ).to_sql()
    assert sql == "ALTER TABLE `users` ALTER COLUMN `name` DROP NOT NULL"
    assert params == ()

    sql, params = AlterTableStatement(d, t, RenameTableAction(d, "users", "users_v2")).to_sql()
    assert sql == "ALTER TABLE `users` RENAME TO `users_v2`"
    assert params == ()


def test_bigquery_ddl_namespace_exports_like_and_clone():
    d = BigQueryDialect()
    target = Table(dialect=d, name="users_copy")
    source = Table(dialect=d, name="users_src")

    sql, params = CreateTableLikeStatement(d, target, source).to_sql()
    assert sql == "CREATE TABLE `users_copy` LIKE `users_src`"
    assert params == ()

    sql, params = CreateTableCloneStatement(d, target, source).to_sql()
    assert sql == "CREATE TABLE `users_copy` CLONE `users_src`"
    assert params == ()


def test_bigquery_ddl_namespace_exports_bq_specific_statements():
    # Smoke: names are exported and classes are the BQ-specific typed statements.
    assert BigQueryCreateTableStatement.__name__ == "BigQueryCreateTableStatement"
    assert BigQueryAlterTableSetOptionsStatement.__name__ == "BigQueryAlterTableSetOptionsStatement"
