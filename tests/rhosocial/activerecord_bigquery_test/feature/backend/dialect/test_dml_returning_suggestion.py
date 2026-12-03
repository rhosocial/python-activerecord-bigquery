# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_dml_returning_suggestion.py
"""BigQuery's DML-return suggestion: operation-aware follow-up, or nothing."""

import pytest
from rhosocial.activerecord.backend.suggestion.definitions import (
    DMLOperation,
    DMLReturningRequest,
    DMLReturningSuggestion,
    FollowUpKeySource,
    FollowUpTiming,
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


_INTEGER_KEY = PrimaryKeyShape(columns=("id",), integer=True, database_generated=True)
_STRING_KEY = PrimaryKeyShape(columns=("code",), integer=False, database_generated=False)


def _table_request(
    primary_key=_INTEGER_KEY, operation=DMLOperation.INSERT, **kwargs
) -> DMLReturningRequest:
    return DMLReturningRequest(
        object_kind=ObjectKind.TABLE,
        primary_key=primary_key,
        operation=operation,
        **kwargs,
    )


def _view_request(**kwargs) -> DMLReturningRequest:
    return DMLReturningRequest(object_kind=ObjectKind.VIEW, primary_key=_INTEGER_KEY, **kwargs)


def _string_table_request(operation, **kwargs) -> DMLReturningRequest:
    return _table_request(primary_key=_STRING_KEY, operation=operation, **kwargs)


def test_dialect_implements_dml_returning_suggestion(dialect):
    assert isinstance(dialect, DMLReturningSuggestionSupport)
    assert isinstance(dialect, BigQueryDMLReturningSuggestionMixin)


def test_suggestion_lives_in_the_suggestion_package(dialect):
    module = type(dialect).suggest_dml_returning.__module__
    assert _SUGGESTION_NAMESPACE in module
    assert module.endswith(".suggestion.dml_returning_suggestion")


def test_suggestion_is_the_shared_value_type(dialect):
    assert isinstance(dialect.suggest_dml_returning(_table_request()), DMLReturningSuggestion)


@pytest.mark.parametrize(
    "operation",
    [DMLOperation.INSERT, DMLOperation.UPDATE, DMLOperation.DELETE],
    ids=["insert", "update", "delete"],
)
def test_view_is_not_writable_for_every_operation(dialect, operation):
    suggestion = dialect.suggest_dml_returning(_view_request(operation=operation))
    assert suggestion.writable is False
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.result is ReturningResult.NONE
    assert suggestion.columns is ReturningColumns.NONE
    assert suggestion.value_type is ReturningValueType.NONE
    assert suggestion.scope is ReturningScope.NONE
    assert suggestion.consistency is ReturningConsistency.NONE
    assert suggestion.follow_up is None


def test_view_stays_unwritable_even_with_a_known_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _view_request(natural_key=True, caller_key=True, bulk=True)
    )
    assert suggestion.writable is False
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.follow_up is None


@pytest.mark.parametrize("bulk", [False, True])
def test_insert_with_a_generated_integer_key_answers_through_last_insert_id(dialect, bulk):
    """The backend fills the integer key itself and reports it via last_insert_id."""
    request = _table_request(bulk=bulk)
    suggestion = dialect.suggest_dml_returning(request)
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.LAST_INSERT_ID
    assert suggestion.result is ReturningResult.SCALAR
    assert suggestion.columns is ReturningColumns.PRIMARY_KEY_ONLY
    assert suggestion.value_type is ReturningValueType.INTEGER
    assert suggestion.scope is (ReturningScope.FIRST_OF_BATCH if bulk else ReturningScope.SINGLE)
    assert suggestion.consistency is ReturningConsistency.NONE
    assert suggestion.follow_up is None


def test_insert_with_a_caller_key_reads_after_the_write_by_primary_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, caller_key=True)
    )
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.value_type is ReturningValueType.ANY
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.consistency is ReturningConsistency.SAME_SESSION
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.AFTER_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.PRIMARY_KEY
    assert suggestion.follow_up.columns is ReturningColumns.ANY
    assert suggestion.follow_up.scope is ReturningScope.SINGLE
    assert suggestion.follow_up.consistency is suggestion.consistency


def test_insert_with_a_natural_key_reads_after_the_write_by_natural_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, natural_key=True)
    )
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.consistency is ReturningConsistency.SAME_SESSION
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.AFTER_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.NATURAL_KEY
    assert suggestion.follow_up.scope is ReturningScope.SINGLE


def test_insert_prefers_the_caller_key_over_a_natural_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, caller_key=True, natural_key=True)
    )
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.key_source is FollowUpKeySource.PRIMARY_KEY


def test_insert_without_a_key_returns_nothing(dialect):
    request = _table_request(primary_key=None)
    suggestion = dialect.suggest_dml_returning(request)
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.follow_up is None


def test_update_with_a_caller_key_reads_after_the_write_by_primary_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.UPDATE, caller_key=True)
    )
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.consistency is ReturningConsistency.SAME_TRANSACTION
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.AFTER_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.PRIMARY_KEY
    assert suggestion.follow_up.scope is ReturningScope.SINGLE
    assert suggestion.follow_up.consistency is suggestion.consistency


def test_update_without_a_caller_key_reads_after_the_write_by_predicate(dialect):
    suggestion = dialect.suggest_dml_returning(_table_request(operation=DMLOperation.UPDATE))
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.consistency is ReturningConsistency.SAME_TRANSACTION
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.AFTER_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.WRITE_PREDICATE


def test_update_does_not_use_the_insert_identity_mechanism(dialect):
    """A generated integer key answers INSERT; it cannot answer an UPDATE."""
    suggestion = dialect.suggest_dml_returning(_table_request(operation=DMLOperation.UPDATE))
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.key_source is FollowUpKeySource.WRITE_PREDICATE


def test_delete_with_a_caller_key_reads_before_the_write_by_primary_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.DELETE, caller_key=True)
    )
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.consistency is ReturningConsistency.SAME_TRANSACTION
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.BEFORE_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.PRIMARY_KEY
    assert suggestion.follow_up.consistency is suggestion.consistency


@pytest.mark.parametrize(
    "write_request",
    [
        _table_request(operation=DMLOperation.DELETE),
        _string_table_request(DMLOperation.DELETE),
        _table_request(operation=DMLOperation.DELETE, natural_key=True),
        _table_request(operation=DMLOperation.DELETE, caller_key=True),
        _table_request(operation=DMLOperation.DELETE, bulk=True),
    ],
    ids=["keyless", "natural", "natural-keyless", "caller", "bulk"],
)
def test_delete_never_reads_after_the_write(dialect, write_request):
    suggestion = dialect.suggest_dml_returning(write_request)
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.BEFORE_WRITE
    assert suggestion.follow_up.scope is ReturningScope.SINGLE
    assert suggestion.follow_up.consistency is ReturningConsistency.SAME_TRANSACTION


def test_delete_without_a_caller_key_reads_before_the_write_by_predicate(dialect):
    suggestion = dialect.suggest_dml_returning(_table_request(operation=DMLOperation.DELETE))
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.BEFORE_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.WRITE_PREDICATE


@pytest.mark.parametrize("bulk", [False, True])
def test_insert_follow_up_stays_single_scope_for_single_and_bulk(dialect, bulk):
    """A follow-up read is defined for one row; bulk cannot widen the scope."""
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, natural_key=True, bulk=bulk)
    )
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.scope is ReturningScope.SINGLE


@pytest.mark.parametrize(
    "operation",
    [DMLOperation.INSERT, DMLOperation.UPDATE, DMLOperation.DELETE],
    ids=["insert", "update", "delete"],
)
@pytest.mark.parametrize(
    "primary_key",
    [_INTEGER_KEY, _STRING_KEY, None],
    ids=["integer", "string", "keyless"],
)
@pytest.mark.parametrize("natural_key", [False, True], ids=["no-natural", "natural"])
@pytest.mark.parametrize("caller_key", [False, True], ids=["no-caller", "caller"])
def test_follow_up_presence_matches_the_mechanism(
    dialect, operation, primary_key, natural_key, caller_key
):
    """Invariant: FOLLOW_UP carries the recipe, no other mechanism carries one."""
    suggestion = dialect.suggest_dml_returning(
        _table_request(
            primary_key=primary_key,
            operation=operation,
            natural_key=natural_key,
            caller_key=caller_key,
        )
    )
    if suggestion.mechanism is ReturningMechanism.FOLLOW_UP:
        assert suggestion.follow_up is not None
        assert suggestion.follow_up.consistency is suggestion.consistency
        assert suggestion.follow_up.scope is ReturningScope.SINGLE
    else:
        assert suggestion.follow_up is None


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
        _table_request(operation=DMLOperation.UPDATE),
        _table_request(operation=DMLOperation.DELETE),
    ]
    for request in requests:
        suggestion = dialect.suggest_dml_returning(request)
        assert suggestion.mechanism not in immediate
        assert isinstance(suggestion.mechanism, ReturningMechanism)
        assert isinstance(suggestion.consistency, ReturningConsistency)
