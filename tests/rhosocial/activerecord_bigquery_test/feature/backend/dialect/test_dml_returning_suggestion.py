# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_dml_returning_suggestion.py
"""BigQuery's insert-return suggestion: follow-up read by key, or nothing."""

import pytest
from rhosocial.activerecord.backend.suggestion.definitions import (
    DMLReturningRequest,
    DMLReturningSuggestion,
    ObjectKind,
    PrimaryKeyShape,
    ReturningColumns,
    ReturningConsistency,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
    ReturningValueType,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    DMLReturningSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.suggestion import (
    BigQueryDMLReturningSuggestionMixin,
)

_SUGGESTION_NAMESPACE = "backend.impl.bigquery.suggestion"


@pytest.fixture
def dialect():
    return BigQueryDialect()


def _integer_key() -> PrimaryKeyShape:
    return PrimaryKeyShape(columns=("id",), integer=True, database_generated=True)


def _string_key() -> PrimaryKeyShape:
    return PrimaryKeyShape(columns=("code",), integer=False, database_generated=False)


def _table_request(primary_key=_integer_key(), **kwargs) -> DMLReturningRequest:
    return DMLReturningRequest(object_kind=ObjectKind.TABLE, primary_key=primary_key, **kwargs)


def _view_request(**kwargs) -> DMLReturningRequest:
    return DMLReturningRequest(object_kind=ObjectKind.VIEW, primary_key=_integer_key(), **kwargs)


def test_dialect_implements_dml_returning_suggestion(dialect):
    assert isinstance(dialect, DMLReturningSuggestionSupport)
    assert isinstance(dialect, BigQueryDMLReturningSuggestionMixin)


def test_suggestion_lives_in_the_suggestion_package(dialect):
    module = type(dialect).suggest_dml_returning.__module__
    assert _SUGGESTION_NAMESPACE in module
    assert module.endswith(".suggestion.dml_returning_suggestion")


def test_suggestion_is_the_shared_value_type(dialect):
    assert isinstance(dialect.suggest_dml_returning(_table_request()), DMLReturningSuggestion)


def test_view_is_not_writable(dialect):
    suggestion = dialect.suggest_dml_returning(_view_request())
    assert suggestion.writable is False
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.result is ReturningResult.NONE
    assert suggestion.columns is ReturningColumns.NONE
    assert suggestion.value_type is ReturningValueType.NONE
    assert suggestion.scope is ReturningScope.NONE
    assert suggestion.consistency is ReturningConsistency.NONE


def test_view_stays_unwritable_even_with_a_known_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _view_request(natural_key=True, caller_key=True, bulk=True)
    )
    assert suggestion.writable is False
    assert suggestion.mechanism is ReturningMechanism.NONE


def test_table_with_natural_key_uses_a_transactional_follow_up(dialect):
    suggestion = dialect.suggest_dml_returning(
        _table_request(primary_key=_string_key(), natural_key=True)
    )
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.value_type is ReturningValueType.ANY
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.consistency is ReturningConsistency.SAME_TRANSACTION


def test_table_with_caller_key_uses_a_transactional_follow_up(dialect):
    request = DMLReturningRequest(object_kind=ObjectKind.TABLE, primary_key=None, caller_key=True)
    suggestion = dialect.suggest_dml_returning(request)
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.consistency is ReturningConsistency.SAME_TRANSACTION


@pytest.mark.parametrize("bulk", [False, True])
def test_table_with_a_key_is_single_scope_for_single_and_bulk(dialect, bulk):
    """A follow-up read is defined for one row; bulk cannot widen the scope."""
    suggestion = dialect.suggest_dml_returning(
        _table_request(primary_key=_string_key(), natural_key=True, bulk=bulk)
    )
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.scope is ReturningScope.SINGLE


@pytest.mark.parametrize("bulk", [False, True])
def test_generated_integer_key_answers_through_last_insert_id(dialect, bulk):
    """The backend fills the integer key itself and reports it via last_insert_id."""
    request = DMLReturningRequest(
        object_kind=ObjectKind.TABLE, primary_key=_integer_key(), bulk=bulk
    )
    suggestion = dialect.suggest_dml_returning(request)
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.LAST_INSERT_ID
    assert suggestion.result is ReturningResult.SCALAR
    assert suggestion.columns is ReturningColumns.PRIMARY_KEY_ONLY
    assert suggestion.value_type is ReturningValueType.INTEGER
    assert suggestion.scope is (
        ReturningScope.FIRST_OF_BATCH if bulk else ReturningScope.SINGLE
    )
    assert suggestion.consistency is ReturningConsistency.NONE


def test_keyless_table_without_a_key_returns_nothing(dialect):
    request = DMLReturningRequest(object_kind=ObjectKind.TABLE, primary_key=None)
    suggestion = dialect.suggest_dml_returning(request)
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.NONE


def test_no_returning_clause_is_ever_suggested(dialect):
    """BigQuery has no RETURNING, OUTPUT or RETURNING INTO."""
    immediate = {
        ReturningMechanism.RETURNING,
        ReturningMechanism.OUTPUT,
        ReturningMechanism.RETURNING_INTO,
    }
    requests = [
        _view_request(),
        _table_request(),
        _table_request(natural_key=True),
        _table_request(caller_key=True),
        _table_request(natural_key=True, bulk=True),
    ]
    for request in requests:
        suggestion = dialect.suggest_dml_returning(request)
        assert suggestion.mechanism not in immediate
        assert isinstance(suggestion.mechanism, ReturningMechanism)
        assert isinstance(suggestion.consistency, ReturningConsistency)
