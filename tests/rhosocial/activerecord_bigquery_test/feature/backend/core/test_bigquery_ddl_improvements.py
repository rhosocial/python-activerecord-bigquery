# tests/rhosocial/activerecord_bigquery_test/feature/backend/core/test_bigquery_ddl_improvements.py
"""Tests for BigQuery DDL improvements: capability gating, UnsupportedFeatureError."""
import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import (
    Column,
    CreateTableStatement,
    CreateViewStatement,
    QueryStatement,
)
from rhosocial.activerecord.backend.expression.objects import Table, View
from rhosocial.activerecord.backend.expression.statements import (
    ColumnDefinition,
    CreateTableOptions,
    DropViewStatement,
)
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect


class TestBigQueryViewCapabilityGating:
    """Tests for BigQuery VIEW DDL capability gating."""

    def test_create_or_replace_view_supported(self):
        """BigQuery supports CREATE OR REPLACE VIEW."""
        dialect = BigQueryDialect()
        assert dialect.supports_create_or_replace_view() is True

    def test_create_view_if_not_exists_supported(self):
        """BigQuery supports CREATE VIEW IF NOT EXISTS.

        Grammar: ``CREATE [ OR REPLACE ] VIEW [ IF NOT EXISTS ] view_name``.
        Evidence (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_view_statement
        """
        dialect = BigQueryDialect()
        assert dialect.supports_if_not_exists_view() is True

    def test_drop_view_if_exists_supported(self):
        """BigQuery supports DROP VIEW IF EXISTS.

        Grammar: ``DROP VIEW [ IF EXISTS ] view_name``.
        Evidence (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_view_statement
        """
        dialect = BigQueryDialect()
        assert dialect.supports_if_exists_view() is True

    def test_view_if_not_exists_renders(self):
        dialect = BigQueryDialect()
        query = QueryStatement(
            dialect, select=[Column(dialect, "id")], from_=Table(dialect, "t")
        )
        sql, params = CreateViewStatement(
            dialect, View(dialect, "v"), query, if_not_exists=True
        ).to_sql()
        assert " ".join(sql.split()) == (
            "CREATE VIEW IF NOT EXISTS `v` AS SELECT `id` FROM `t`"
        )
        assert params == ()

    def test_drop_view_if_exists_renders(self):
        dialect = BigQueryDialect()
        sql, params = DropViewStatement(
            dialect, View(dialect, "v"), if_exists=True
        ).to_sql()
        assert sql == "DROP VIEW IF EXISTS `v`"
        assert params == ()

    def test_view_rejects_or_replace_with_if_not_exists(self):
        """The DDL page says the two header qualifiers cannot appear together."""
        dialect = BigQueryDialect()
        query = QueryStatement(
            dialect, select=[Column(dialect, "id")], from_=Table(dialect, "t")
        )
        with pytest.raises(ValueError, match="OR REPLACE together with IF NOT EXISTS"):
            CreateViewStatement(
                dialect,
                View(dialect, "v"),
                query,
                replace=True,
                if_not_exists=True,
            ).to_sql()

    def test_materialized_view_supported(self):
        """BigQuery has native materialized views.

        Refresh is option-driven (``OPTIONS(enable_refresh=…,
        refresh_interval_minutes=…)``) because BigQuery has no
        ``REFRESH MATERIALIZED VIEW`` statement.
        """
        dialect = BigQueryDialect()
        assert dialect.supports_materialized_view() is True
        assert dialect.supports_refresh_materialized_view() is False


class TestBigQuerySchemaCapabilityGating:
    """Tests for BigQuery SCHEMA DDL capability gating."""

    def test_create_schema_supported(self):
        """BigQuery supports CREATE SCHEMA (CREATE DATASET)."""
        dialect = BigQueryDialect()
        assert dialect.supports_create_schema() is True

    def test_drop_schema_supported(self):
        """BigQuery supports DROP SCHEMA (DROP DATASET)."""
        dialect = BigQueryDialect()
        assert dialect.supports_drop_schema() is True

    def test_schema_if_not_exists_supported(self):
        """BigQuery supports CREATE SCHEMA IF NOT EXISTS."""
        dialect = BigQueryDialect()
        assert dialect.supports_schema_if_not_exists() is True

    def test_schema_if_exists_supported(self):
        """BigQuery supports DROP SCHEMA IF EXISTS."""
        dialect = BigQueryDialect()
        assert dialect.supports_schema_if_exists() is True

    def test_schema_cascade_and_restrict_supported(self):
        """BigQuery supports both spellings of ``DROP SCHEMA``'s qualifier.

        The grammar is ``DROP SCHEMA [IF EXISTS] name [CASCADE | RESTRICT]``;
        RESTRICT is the default. The previous declaration answered ``False``
        for CASCADE, which the documentation contradicts. Both probes are now
        declared, so the renderer can express either request instead of
        refusing one of them.

        Evidence (fetched 2026-10-07):
        https://docs.cloud.google.com/bigquery/docs/managing-datasets
        https://cloud.google.com/blog/topics/developers-practitioners/spring-forward-bigquery-user-friendly-sql
        """
        dialect = BigQueryDialect()
        assert dialect.supports_schema_cascade() is True
        assert dialect.supports_schema_restrict() is True


class TestBigQueryTableDeclarationGating:
    def test_table_declaration_defaults_are_absent(self):
        dialect = BigQueryDialect()
        expression = CreateTableStatement(
            dialect,
            Table(dialect, "plain_table_defaults"),
            [ColumnDefinition(dialect, "id", IntegerType(dialect))],
        )
        sql, params = expression.to_sql()
        assert expression.inherits == []
        assert expression.tablespace is None
        assert "plain_table_defaults" in sql.lower()
        assert "id" in sql.lower()
        assert params == ()

    def test_table_rejects_or_replace_with_if_not_exists(self):
        """``OR REPLACE TABLE IF NOT EXISTS`` is not BigQuery's grammar."""
        dialect = BigQueryDialect()
        expression = CreateTableStatement(
            dialect,
            Table(dialect, "t"),
            [ColumnDefinition(dialect, "id", IntegerType(dialect))],
            if_not_exists=True,
            table_options=CreateTableOptions(dialect, or_replace=True),
        )
        with pytest.raises(ValueError, match="OR REPLACE together with IF NOT EXISTS"):
            expression.to_sql()

    def test_table_inherits_is_propagated_and_rejected(self):
        dialect = BigQueryDialect()
        assert dialect.supports_table_inheritance() is False
        expression = CreateTableStatement(
            dialect,
            Table(dialect, "inherited"),
            [ColumnDefinition(dialect, "id", IntegerType(dialect))],
            inherits=[Table(dialect, "parent_a"), Table(dialect, "parent_b")],
        )
        assert [parent.name for parent in expression.inherits] == ["parent_a", "parent_b"]
        with pytest.raises(UnsupportedFeatureError, match="INHERITS"):
            expression.to_sql()

    def test_table_tablespace_is_propagated_and_rejected(self):
        dialect = BigQueryDialect()
        assert dialect.supports_table_tablespace() is False
        expression = CreateTableStatement(
            dialect,
            Table(dialect, "tablespaced"),
            [ColumnDefinition(dialect, "id", IntegerType(dialect))],
            tablespace="ts_data",
        )
        assert expression.tablespace == "ts_data"
        with pytest.raises(UnsupportedFeatureError, match="TABLESPACE"):
            expression.to_sql()
