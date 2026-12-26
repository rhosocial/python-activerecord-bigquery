# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_bigquery_constraint_alter_narrowing.py
"""BigQuery ALTER TABLE constraint narrowing (formatter/action level).

BigQuery can only ADD a named/unnamed FOREIGN KEY (NOT ENFORCED) and DROP a
named constraint (no CASCADE).  The formatter refuses unsupported shapes rather
than emitting invalid SQL.
"""
import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import AlterTableStatement
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    TableCheckConstraint,
    TableConstraint,
    TableForeignKeyConstraint,
    TablePrimaryKeyConstraint,
)
from rhosocial.activerecord.backend.expression.statements.ddl_alter import (
    AddTableConstraintAction,
    DropTableConstraintAction,
)
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect


@pytest.fixture
def dialect():
    return BigQueryDialect()


def _table(dialect):
    return Table(dialect, "events", schema_name="ds")


def _fk(dialect, *, name="fk_code", not_enforced=True):
    return TableConstraint(
        dialect,
        branch=TableForeignKeyConstraint(
            dialect, ["code"], (Table(dialect, "parents"), ["id"])
        ),
        name=name,
        not_enforced=not_enforced,
    )


def test_add_foreign_key_constraint_renders():
    dialect = BigQueryDialect()
    stmt = AlterTableStatement(
        dialect,
        _table(dialect),
        AddTableConstraintAction(dialect, _fk(dialect)),
    )
    sql, params = stmt.to_sql()
    assert sql == (
        "ALTER TABLE `ds`.`events` ADD CONSTRAINT `fk_code` "
        "FOREIGN KEY (`code`) REFERENCES `parents`(`id`) NOT ENFORCED"
    )
    assert params == ()


def test_add_foreign_key_requires_not_enforced():
    dialect = BigQueryDialect()
    stmt = AlterTableStatement(
        dialect,
        _table(dialect),
        AddTableConstraintAction(dialect, _fk(dialect, not_enforced=False)),
    )
    with pytest.raises(UnsupportedFeatureError) as caught:
        stmt.to_sql()
    assert "NOT ENFORCED" in str(caught.value)


def test_add_primary_key_constraint_is_refused():
    dialect = BigQueryDialect()
    pk = TableConstraint(
        dialect,
        branch=TablePrimaryKeyConstraint(dialect, ["id"]),
        name="pk_events",
        not_enforced=True,
    )
    stmt = AlterTableStatement(dialect, _table(dialect), AddTableConstraintAction(dialect, pk))
    with pytest.raises(UnsupportedFeatureError) as caught:
        stmt.to_sql()
    assert "PRIMARY KEY" in str(caught.value)


def test_add_check_constraint_is_refused():
    dialect = BigQueryDialect()
    check = TableConstraint(
        dialect,
        branch=TableCheckConstraint(dialect, "id > 0"),
        name="ck_events",
    )
    stmt = AlterTableStatement(dialect, _table(dialect), AddTableConstraintAction(dialect, check))
    with pytest.raises(UnsupportedFeatureError):
        stmt.to_sql()


def test_drop_named_constraint_renders():
    dialect = BigQueryDialect()
    stmt = AlterTableStatement(
        dialect,
        _table(dialect),
        DropTableConstraintAction(dialect, "fk_code"),
    )
    sql, params = stmt.to_sql()
    assert sql == "ALTER TABLE `ds`.`events` DROP CONSTRAINT `fk_code`"
    assert params == ()


def test_drop_named_constraint_if_exists_renders():
    dialect = BigQueryDialect()
    stmt = AlterTableStatement(
        dialect,
        _table(dialect),
        DropTableConstraintAction(dialect, "fk_code", if_exists=True),
    )
    sql, _ = stmt.to_sql()
    assert sql == "ALTER TABLE `ds`.`events` DROP CONSTRAINT IF EXISTS `fk_code`"


def test_drop_constraint_cascade_is_refused():
    dialect = BigQueryDialect()
    stmt = AlterTableStatement(
        dialect,
        _table(dialect),
        DropTableConstraintAction(dialect, "fk_code", cascade=True),
    )
    with pytest.raises(UnsupportedFeatureError) as caught:
        stmt.to_sql()
    assert "CASCADE" in str(caught.value)
