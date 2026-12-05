# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_dml_returning_suggestion.py
"""BigQuery's DML-return suggestion: operation-aware follow-up, or nothing.

The closed vocabulary is an enum: a refusal's ``alternatives`` is a tuple of
``DMLReturningFallback`` kinds rather than free prose. The prose that used to
live in ``alternatives`` moved into ``reason``, so it is asserted below instead.
"""

import pytest
from rhosocial.activerecord.backend.suggestion.definitions import (
    BatchKeyLayout,
    DMLOperation,
    DMLReturningFallback,
    DMLReturningRequest,
    DMLReturningSuggestion,
    FollowUpKeySource,
    FollowUpLock,
    FollowUpTiming,
    ObjectKind,
    PrimaryKeyShape,
    ReturningColumns,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
    SuggestionPropertyReport,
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
    assert suggestion.scope is ReturningScope.NONE
    assert suggestion.follow_up is None


def test_view_stays_unwritable_even_with_a_known_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _view_request(natural_key=True, caller_key=True, bulk=True)
    )
    assert suggestion.writable is False
    assert suggestion.mechanism is ReturningMechanism.NONE
    assert suggestion.follow_up is None


@pytest.mark.parametrize("bulk", [False, True])
def test_insert_with_a_generated_integer_key_answers_with_an_immediate_scalar(dialect, bulk):
    """The backend fills the integer key itself and reports it immediately."""
    request = _table_request(bulk=bulk)
    suggestion = dialect.suggest_dml_returning(request)
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.IMMEDIATE
    assert suggestion.result is ReturningResult.SCALAR
    assert suggestion.columns is ReturningColumns.KEY_ONLY
    assert suggestion.scope is (ReturningScope.BATCH_SCALAR if bulk else ReturningScope.SINGLE)
    assert suggestion.follow_up is None
    assert suggestion.batch_keys is (BatchKeyLayout.FROM_FIRST if bulk else BatchKeyLayout.NONE)


def test_insert_with_a_caller_key_reads_after_the_write_by_primary_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, caller_key=True)
    )
    assert suggestion.writable is True
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.result is ReturningResult.ROW
    assert suggestion.columns is ReturningColumns.ANY
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.AFTER_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.PRIMARY_KEY
    assert suggestion.follow_up.lock is FollowUpLock.NONE


def test_insert_with_a_natural_key_reads_after_the_write_by_natural_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, natural_key=True)
    )
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.AFTER_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.NATURAL_KEY
    assert suggestion.follow_up.lock is FollowUpLock.NONE


def test_insert_prefers_the_caller_key_over_a_natural_key(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, caller_key=True, natural_key=True)
    )
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.key_source is FollowUpKeySource.PRIMARY_KEY
    assert suggestion.follow_up.lock is FollowUpLock.NONE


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
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.AFTER_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.PRIMARY_KEY
    assert suggestion.follow_up.lock is FollowUpLock.NONE


def test_update_without_a_caller_key_reads_after_the_write_by_predicate(dialect):
    suggestion = dialect.suggest_dml_returning(_table_request(operation=DMLOperation.UPDATE))
    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.AFTER_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.WRITE_PREDICATE
    assert suggestion.follow_up.lock is FollowUpLock.NONE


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
    assert suggestion.follow_up is not None
    assert suggestion.follow_up.timing is FollowUpTiming.BEFORE_WRITE
    assert suggestion.follow_up.key_source is FollowUpKeySource.PRIMARY_KEY
    assert suggestion.follow_up.lock is FollowUpLock.NONE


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
    assert suggestion.scope is ReturningScope.SINGLE
    assert suggestion.follow_up.lock is FollowUpLock.NONE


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
    assert suggestion.batch_keys is BatchKeyLayout.NONE
    assert suggestion.follow_up is not None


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
        assert suggestion.scope is ReturningScope.SINGLE
        assert suggestion.follow_up.lock is FollowUpLock.NONE
        assert suggestion.batch_keys is BatchKeyLayout.NONE
    else:
        assert suggestion.follow_up is None


def test_no_returning_clause_is_ever_suggested(dialect):
    """BigQuery has no RETURNING, OUTPUT or RETURNING INTO clause to offer."""
    for spelling in ("RETURNING", "OUTPUT", "RETURNING_INTO"):
        assert not hasattr(ReturningMechanism, spelling)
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
        assert isinstance(suggestion.mechanism, ReturningMechanism)
        assert suggestion.mechanism in {
            ReturningMechanism.IMMEDIATE,
            ReturningMechanism.FOLLOW_UP,
            ReturningMechanism.NONE,
        }
        if suggestion.mechanism is ReturningMechanism.IMMEDIATE:
            # The only immediate answer is the scalar identity, never a row.
            assert suggestion.result is ReturningResult.SCALAR
            assert suggestion.columns is ReturningColumns.KEY_ONLY


_REQUEST_FACTS = (
    "object_kind",
    "primary_key",
    "natural_key",
    "caller_key",
    "bulk",
    "operation",
)

_COVERAGE_REQUESTS = (
    (_view_request(), "view"),
    (_table_request(), "insert-generated-key"),
    (_table_request(bulk=True), "insert-generated-key-bulk"),
    (_string_table_request(DMLOperation.INSERT, caller_key=True), "insert-caller-key"),
    (_string_table_request(DMLOperation.INSERT, natural_key=True), "insert-natural-key"),
    (_table_request(primary_key=None), "insert-no-key"),
    (_table_request(operation=DMLOperation.UPDATE), "update-predicate"),
    (_string_table_request(DMLOperation.UPDATE, caller_key=True), "update-caller-key"),
    (_table_request(operation=DMLOperation.DELETE), "delete-predicate"),
    (_string_table_request(DMLOperation.DELETE, caller_key=True), "delete-caller-key"),
    (_table_request(bulk=True, operation=DMLOperation.DELETE), "delete-bulk"),
)


@pytest.mark.parametrize(
    "write_request",
    [case[0] for case in _COVERAGE_REQUESTS],
    ids=[case[1] for case in _COVERAGE_REQUESTS],
)
def test_every_answer_reports_all_six_request_facts(dialect, write_request):
    """The plan covers the whole request, and never refuses without a reason."""
    suggestion = dialect.suggest_dml_returning(write_request)

    assert [report.name for report in suggestion.property_reports] == list(_REQUEST_FACTS)
    assert all(
        isinstance(report, SuggestionPropertyReport) for report in suggestion.property_reports
    )
    for report in suggestion.property_reports:
        if not report.honoured:
            assert report.reason, f"{report.name} is refused without a reason"
        else:
            assert report.reason == "", f"{report.name} is honoured but carries a reason"


def _honoured(suggestion) -> set:
    return {report.name for report in suggestion.property_reports if report.honoured}


def test_the_plan_marks_the_key_it_reads_back_by_as_honoured(dialect):
    by_natural = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, natural_key=True)
    )
    assert "natural_key" in _honoured(by_natural)
    assert "primary_key" not in _honoured(by_natural)
    assert "caller_key" not in _honoured(by_natural)

    by_caller = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, caller_key=True)
    )
    assert "primary_key" in _honoured(by_caller)
    assert "caller_key" in _honoured(by_caller)
    assert "natural_key" not in _honoured(by_caller)


def test_a_generated_key_answer_honours_the_key_and_the_batch_scope(dialect):
    single = dialect.suggest_dml_returning(_table_request())
    batch = dialect.suggest_dml_returning(_table_request(bulk=True))
    for suggestion in (single, batch):
        assert suggestion.state == "valued"
        assert "primary_key" in _honoured(suggestion)
        assert "bulk" in _honoured(suggestion)
        assert "natural_key" not in _honoured(suggestion)
        assert "caller_key" not in _honoured(suggestion)


def test_a_view_refusal_states_why_and_names_an_alternative(dialect):
    suggestion = dialect.suggest_dml_returning(
        _view_request(natural_key=True, caller_key=True, bulk=True)
    )

    assert suggestion.state == "absent"
    assert suggestion.alternatives == (DMLReturningFallback.WRITABLE_OBJECT,)
    # The prose that used to spell the alternative out now lives in reason.
    assert "write the view's base table instead" in suggestion.reason
    refused = {report.name for report in suggestion.property_reports if not report.honoured}
    assert refused == {"primary_key", "natural_key", "caller_key", "bulk"}


def test_a_keyless_insert_states_why_and_what_would_make_it_readable(dialect):
    suggestion = dialect.suggest_dml_returning(_table_request(primary_key=None))

    assert suggestion.state == "absent"
    assert suggestion.alternatives == (DMLReturningFallback.SUPPLY_KEY,)
    # Every wording that used to be a separate alternative still reads, and the
    # generated-key clause is named for this keyless shape.
    for prose in (
        "supply the caller key so the inserted row can be read back",
        "declare a natural key",
        "declare a single INTEGER database-generated primary key",
    ):
        assert prose in suggestion.reason
    assert "primary_key" not in _honoured(suggestion)
    assert {"natural_key", "caller_key", "bulk"} <= set(
        report.name for report in suggestion.property_reports if not report.honoured
    )


def test_a_generated_key_shape_does_not_ask_for_a_natural_key_to_be_created(dialect):
    """The conditional clause follows the key shape, as it did as a list."""
    suggestion = dialect.suggest_dml_returning(
        _table_request(
            primary_key=PrimaryKeyShape(columns=("id",), integer=True, database_generated=False)
        )
    )

    assert suggestion.alternatives == (DMLReturningFallback.SUPPLY_KEY,)
    assert "declare a single INTEGER database-generated primary key" in suggestion.reason
    assert "declare a natural key" in suggestion.reason


def test_a_follow_up_that_cannot_widen_a_batch_says_so(dialect):
    suggestion = dialect.suggest_dml_returning(
        _string_table_request(DMLOperation.INSERT, natural_key=True, bulk=True)
    )

    assert suggestion.mechanism is ReturningMechanism.FOLLOW_UP
    assert suggestion.state == "valued"
    assert "bulk" not in _honoured(suggestion)
    bulk_report = next(report for report in suggestion.property_reports if report.name == "bulk")
    assert bulk_report.reason
