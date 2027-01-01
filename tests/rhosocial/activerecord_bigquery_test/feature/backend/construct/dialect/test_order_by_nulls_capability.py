# tests/rhosocial/activerecord_bigquery_test/feature/backend/construct/dialect/test_order_by_nulls.py
import pytest

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import Column, OrderByItem
from rhosocial.activerecord.backend.expression.query_parts.query_parts import NullsOrder, SortDirection
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect


def test_bigquery_nulls_ordering_capability_and_default():
    d = BigQueryDialect()
    assert d.supports_nulls_first_last() is False
    assert d.default_nulls_order(SortDirection.ASC) == NullsOrder.FIRST
    assert d.default_nulls_order(SortDirection.DESC) == NullsOrder.LAST


def test_bigquery_rejects_explicit_nulls_order_without_emulation():
    d = BigQueryDialect()
    with pytest.raises(UnsupportedFeatureError):
        OrderByItem(d, Column(d, "id"), "asc", "first").to_sql()
