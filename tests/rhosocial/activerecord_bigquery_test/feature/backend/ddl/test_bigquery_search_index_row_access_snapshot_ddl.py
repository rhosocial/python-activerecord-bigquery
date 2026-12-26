# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_bigquery_search_index_row_access_snapshot_ddl.py
"""BigQuery SEARCH INDEX / ROW ACCESS POLICY / SNAPSHOT TABLE DDL statements.

These are BigQuery-specific statement shapes (not plain CREATE INDEX and not
generic table clone).  The tests pin the emitted SQL and the basic validation.
"""
import pytest

from rhosocial.activerecord.backend.expression.objects import Index, Table
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.expression.ddl import (
    BigQueryCreateRowAccessPolicyStatement,
    BigQueryCreateSearchIndexStatement,
    BigQueryCreateSnapshotTableStatement,
    BigQueryDropAllRowAccessPoliciesStatement,
    BigQueryDropRowAccessPolicyStatement,
    BigQueryDropSearchIndexStatement,
    BigQuerySearchIndexColumn,
)


@pytest.fixture
def dialect():
    return BigQueryDialect()


def _table(dialect, name="t", schema="ds"):
    return Table(dialect, name, schema_name=schema)


def _index(dialect, name="idx", schema=None):
    return Index(dialect, name, schema_name=schema)


class TestSearchIndexDDL:
    def test_create_search_index_all_columns(self, dialect):
        stmt = BigQueryCreateSearchIndexStatement(
            dialect, _index(dialect, "sidx"), _table(dialect, "logs"), all_columns=True
        )
        sql, params = stmt.to_sql()
        assert sql == "CREATE SEARCH INDEX `sidx` ON `ds`.`logs` (ALL COLUMNS)"
        assert params == ()

    def test_create_search_index_if_not_exists_columns(self, dialect):
        stmt = BigQueryCreateSearchIndexStatement(
            dialect,
            _index(dialect, "sidx"),
            _table(dialect, "logs"),
            columns=["message", "payload"],
            if_not_exists=True,
        )
        sql, _ = stmt.to_sql()
        assert sql == (
            "CREATE SEARCH INDEX IF NOT EXISTS `sidx` ON `ds`.`logs` (`message`, `payload`)"
        )

    def test_create_search_index_column_options_and_index_options(self, dialect):
        stmt = BigQueryCreateSearchIndexStatement(
            dialect,
            _index(dialect, "sidx"),
            _table(dialect, "logs"),
            columns=[
                BigQuerySearchIndexColumn("message", options={"analyzer": "LOG_ANALYZER"}),
                "payload",
            ],
            options={"analyzer": "NO_OP_ANALYZER"},
        )
        sql, _ = stmt.to_sql()
        assert sql == (
            "CREATE SEARCH INDEX `sidx` ON `ds`.`logs` "
            "(`message` OPTIONS(analyzer = 'LOG_ANALYZER'), `payload`) "
            "OPTIONS(analyzer = 'NO_OP_ANALYZER')"
        )

    def test_create_search_index_all_columns_with_column_options(self, dialect):
        stmt = BigQueryCreateSearchIndexStatement(
            dialect,
            _index(dialect, "sidx"),
            _table(dialect, "logs"),
            all_columns=True,
            all_columns_options=[
                BigQuerySearchIndexColumn(
                    "id",
                    options={"index_granularity": "INDEX_ALL_GRANULARITY"},
                )
            ],
        )
        sql, _ = stmt.to_sql()
        assert sql == (
            "CREATE SEARCH INDEX `sidx` ON `ds`.`logs` "
            "(ALL COLUMNS WITH COLUMN OPTIONS(`id` OPTIONS(index_granularity = 'INDEX_ALL_GRANULARITY')))"
        )

    def test_drop_search_index(self, dialect):
        stmt = BigQueryDropSearchIndexStatement(
            dialect, _index(dialect, "sidx"), _table(dialect, "logs"), if_exists=True
        )
        sql, params = stmt.to_sql()
        assert sql == "DROP SEARCH INDEX IF EXISTS `sidx` ON `ds`.`logs`"
        assert params == ()

    def test_create_search_index_requires_target(self, dialect):
        with pytest.raises(ValueError):
            BigQueryCreateSearchIndexStatement(
                dialect, _index(dialect, "sidx"), _table(dialect, "logs")
            )

    def test_create_search_index_rejects_mixed_targets(self, dialect):
        with pytest.raises(ValueError):
            BigQueryCreateSearchIndexStatement(
                dialect,
                _index(dialect, "sidx"),
                _table(dialect, "logs"),
                all_columns=True,
                columns=["a"],
            )


class TestRowAccessPolicyDDL:
    def test_create_row_access_policy(self, dialect):
        stmt = BigQueryCreateRowAccessPolicyStatement(
            dialect,
            "region_filter",
            _table(dialect, "orders"),
            "region = 'APAC'",
            grantees=["user:alice@example.com", "group:sales@example.com"],
        )
        sql, params = stmt.to_sql()
        assert sql == (
            "CREATE ROW ACCESS POLICY `region_filter` ON `ds`.`orders` "
            "GRANT TO ('user:alice@example.com', 'group:sales@example.com') "
            "FILTER USING (region = 'APAC')"
        )
        assert params == ()

    def test_create_row_access_policy_or_replace(self, dialect):
        stmt = BigQueryCreateRowAccessPolicyStatement(
            dialect,
            "region_filter",
            _table(dialect, "orders"),
            "TRUE",
            or_replace=True,
        )
        sql, _ = stmt.to_sql()
        assert sql.startswith("CREATE OR REPLACE ROW ACCESS POLICY `region_filter` ON `ds`.`orders`")

    def test_create_row_access_policy_rejects_or_replace_with_if_not_exists(self, dialect):
        with pytest.raises(ValueError):
            BigQueryCreateRowAccessPolicyStatement(
                dialect,
                "p",
                _table(dialect, "t"),
                "TRUE",
                or_replace=True,
                if_not_exists=True,
            )

    def test_drop_row_access_policy(self, dialect):
        stmt = BigQueryDropRowAccessPolicyStatement(
            dialect, "region_filter", _table(dialect, "orders"), if_exists=True
        )
        sql, params = stmt.to_sql()
        assert sql == "DROP ROW ACCESS POLICY IF EXISTS `region_filter` ON `ds`.`orders`"
        assert params == ()

    def test_drop_all_row_access_policies(self, dialect):
        stmt = BigQueryDropAllRowAccessPoliciesStatement(dialect, _table(dialect, "orders"))
        sql, params = stmt.to_sql()
        assert sql == "DROP ALL ROW ACCESS POLICIES ON `ds`.`orders`"
        assert params == ()


class TestSnapshotTableDDL:
    def test_create_snapshot_table(self, dialect):
        stmt = BigQueryCreateSnapshotTableStatement(
            dialect,
            _table(dialect, "orders_snap"),
            _table(dialect, "orders"),
        )
        sql, params = stmt.to_sql()
        assert sql == "CREATE SNAPSHOT TABLE `ds`.`orders_snap` CLONE `ds`.`orders`"
        assert params == ()

    def test_create_snapshot_table_with_time_and_options(self, dialect):
        stmt = BigQueryCreateSnapshotTableStatement(
            dialect,
            _table(dialect, "orders_snap"),
            _table(dialect, "orders"),
            if_not_exists=True,
            as_of="TIMESTAMP '2026-01-01 00:00:00+00'",
            options={"expiration_timestamp": "TIMESTAMP '2026-02-01 00:00:00+00'"},
        )
        sql, _ = stmt.to_sql()
        assert sql == (
            "CREATE SNAPSHOT TABLE IF NOT EXISTS `ds`.`orders_snap` CLONE `ds`.`orders` "
            "FOR SYSTEM_TIME AS OF TIMESTAMP '2026-01-01 00:00:00+00' "
            "OPTIONS(expiration_timestamp = 'TIMESTAMP \\'2026-02-01 00:00:00+00\\'')"
        )
