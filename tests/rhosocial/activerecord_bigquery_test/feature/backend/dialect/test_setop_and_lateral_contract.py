# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_setop_and_lateral_contract.py
"""BigQuery: one qualified spelling for both node shapes, and LATERAL refused.

The mandatory ALL/DISTINCT qualifier is a spelling, so it is answered once by
``set_operation_keyword`` and read by the binary formatter and the compound
statement alike -- the statement formatter no longer writes a bare operator.
Parenthesised operands keep a nested compound grouped. Result-level ORDER BY /
LIMIT is expressed by wrapping the compound in a ``Subquery``; a per-arm trailing
clause is refused by name.

GoogleSQL has no LATERAL and no correlated FROM subquery, so the capability gate
refuses a lateral source instead of writing a keyword the server does not know.

**Not server-verified.** No BigQuery instance exists here; every assertion is a
render assertion.
"""
import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import (
    Column,
    LimitOffsetClause,
    OrderByClause,
    QueryStatement,
    SetOperationStatement,
    Subquery,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.sources.query_sources import (
    LateralExpression,
    SetOperation,
)
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect


@pytest.fixture
def dialect() -> BigQueryDialect:
    return BigQueryDialect(version=(2, 0, 0))


def _arm(dialect, table, **clauses):
    return QueryStatement(
        dialect, select=[Column(dialect, "a")], from_=Table(dialect, table), **clauses
    )


@pytest.mark.parametrize(
    "op, expected",
    [
        ("union", "UNION DISTINCT"),
        ("union_all", "UNION ALL"),
        ("intersect", "INTERSECT DISTINCT"),
        ("except", "EXCEPT DISTINCT"),
    ],
)
def test_statement_formatter_writes_the_same_qualified_spelling(dialect, op, expected):
    left = _arm(dialect, "t1")
    right = _arm(dialect, "t2")

    binary_sql, _ = SetOperation(dialect, op=op, left=left, right=right).to_sql()
    statement_sql, _ = SetOperationStatement(dialect, op=op, parts=[left, right]).to_sql()

    assert f" {expected} " in binary_sql
    assert statement_sql == binary_sql
    assert statement_sql.startswith("SELECT `a` FROM `t1`")


def test_statement_formatter_consults_the_operation_probe(dialect, monkeypatch):
    monkeypatch.setattr(dialect, "supports_intersect", lambda: False)
    node = SetOperationStatement(
        dialect, op="intersect", parts=[_arm(dialect, "t1"), _arm(dialect, "t2")]
    )

    with pytest.raises(UnsupportedFeatureError, match="INTERSECT DISTINCT"):
        node.to_sql()


def test_nested_compound_stays_grouped(dialect):
    inner = SetOperation(
        dialect, op="union_all", left=_arm(dialect, "t1"), right=_arm(dialect, "t2")
    )
    outer = SetOperation(dialect, op="intersect", left=inner, right=_arm(dialect, "t3"))

    sql, _ = outer.to_sql()

    assert sql == (
        "(SELECT `a` FROM `t1` UNION ALL SELECT `a` FROM `t2`) "
        "INTERSECT DISTINCT SELECT `a` FROM `t3`"
    )
    assert dialect.supports_set_operation_parenthesized_arms() is True


def test_trailing_clauses_are_not_advertised(dialect):
    assert dialect.supports_set_operation_order_by() is False
    assert dialect.supports_set_operation_limit_offset() is False
    assert dialect.supports_set_operation_for_update() is False


def test_trailing_order_by_is_refused(dialect):
    node = SetOperationStatement(
        dialect,
        op="union_all",
        parts=[_arm(dialect, "t1"), _arm(dialect, "t2")],
        order_by=OrderByClause(dialect, [Column(dialect, "a")]),
    )

    with pytest.raises(UnsupportedFeatureError, match="ORDER BY"):
        node.to_sql()


def test_arm_order_by_is_parenthesised_as_a_grouped_operand(dialect):
    """Parenthesised operands are the grammar's grouping form, so an arm clause rides inside."""
    left = _arm(dialect, "t1", order_by=OrderByClause(dialect, [Column(dialect, "a")]))
    right = _arm(dialect, "t2")
    node = SetOperationStatement(dialect, op="union_all", parts=[left, right])

    sql, _ = node.to_sql()

    assert sql == (
        "(SELECT `a` FROM `t1` ORDER BY `a`) UNION ALL SELECT `a` FROM `t2`"
    )


def test_arm_limit_offset_is_parenthesised_as_a_grouped_operand(dialect):
    left = _arm(dialect, "t1")
    right = _arm(dialect, "t2", limit_offset=LimitOffsetClause(dialect, limit=5))
    node = SetOperationStatement(dialect, op="union_all", parts=[left, right])

    sql, params = node.to_sql()

    assert sql == (
        "SELECT `a` FROM `t1` UNION ALL (SELECT `a` FROM `t2` LIMIT ?)"
    )
    assert params == (5,)


def test_result_level_clause_goes_through_a_wrapping_subquery(dialect):
    compound = SetOperationStatement(
        dialect, op="union_all", parts=[_arm(dialect, "t1"), _arm(dialect, "t2")]
    )
    wrapper = QueryStatement(
        dialect,
        select=[Column(dialect, "a")],
        from_=Subquery(dialect, compound, alias="u"),
        order_by=OrderByClause(dialect, [(Column(dialect, "a"), "DESC")]),
        limit_offset=LimitOffsetClause(dialect, limit=5),
    )

    sql, params = wrapper.to_sql()

    assert sql == (
        "SELECT `a` FROM (SELECT `a` FROM `t1` UNION ALL SELECT `a` FROM `t2`) AS `u` "
        "ORDER BY `a` DESC LIMIT ?"
    )
    assert params == (5,)


def test_lateral_is_refused_by_the_capability_gate(dialect):
    lateral = LateralExpression(dialect, Subquery(dialect, "SELECT 1"), alias="w")

    assert dialect.supports_lateral_join() is False
    with pytest.raises(UnsupportedFeatureError, match="LATERAL"):
        lateral.to_sql()
