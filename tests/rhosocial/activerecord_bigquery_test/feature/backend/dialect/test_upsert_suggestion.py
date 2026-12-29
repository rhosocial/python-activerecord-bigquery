# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_upsert_suggestion.py
"""BigQuery's upsert answer: every INSERT-conflict question is refused.

GoogleSQL expresses "insert, or update the row that is already there" with
``MERGE``, a statement of its own. No INSERT conflict clause exists, so a table
request is refused and pointed at the other statement form; a view is not
assumed writable, which is a separate refusal. The tests construct only the
dialect: an answer is a value, never a connection.
"""

import pytest

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.suggestion import (
    BigQueryUpsertSuggestionMixin,
)
from rhosocial.activerecord.backend.suggestion import (
    ConflictAction,
    ObjectKind,
    SuggestionAnswerStatus,
    UpsertFallback,
    UpsertRequest,
    UpsertSuggestion,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    UpsertSuggestionSupport,
)

_MERGE_REASON = "upsert here is MERGE, a separate statement, not an INSERT conflict clause"
_NOT_WRITABLE_REASON = "a view is not assumed writable"


@pytest.fixture
def dialect():
    return BigQueryDialect()


def test_dialect_implements_the_upsert_suggestion(dialect):
    assert isinstance(dialect, UpsertSuggestionSupport)
    assert isinstance(dialect, BigQueryUpsertSuggestionMixin)


def test_the_answer_lives_in_the_suggestion_package(dialect):
    module = type(dialect).suggest_upsert.__module__
    assert module.endswith(".backend.impl.bigquery.suggestion.upsert_suggestion")


def test_a_do_nothing_table_request_is_refused_with_the_other_statement(dialect):
    answer = dialect.suggest_upsert(UpsertRequest(action=ConflictAction.DO_NOTHING))

    assert isinstance(answer, UpsertSuggestion)
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.mechanism is None
    assert answer.target_mode is None
    assert answer.alternatives == (UpsertFallback.OTHER_STATEMENT,)
    assert answer.reason == _MERGE_REASON


@pytest.mark.parametrize(
    "upsert_request",
    [
        UpsertRequest(action=ConflictAction.DO_UPDATE, update_columns=("a",)),
        UpsertRequest(
            action=ConflictAction.DO_UPDATE, target=("owner", "key"), update_columns=("a",)
        ),
        UpsertRequest(
            action=ConflictAction.DO_UPDATE,
            target=("owner", "key"),
            update_columns=("a",),
            guarded_update=True,
        ),
        UpsertRequest(action=ConflictAction.DO_NOTHING, bulk=True),
    ],
    ids=["implicit-target", "named-target", "guarded", "bulk"],
)
def test_every_table_request_shape_is_refused_alike(dialect, upsert_request):
    """The refusal is the same value: no clause exists to express any of them."""
    answer = dialect.suggest_upsert(upsert_request)

    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.mechanism is None
    assert answer.target_mode is None
    assert answer.alternatives == (UpsertFallback.OTHER_STATEMENT,)
    assert answer.reason == _MERGE_REASON


def test_a_refusal_is_a_value_not_an_exception(dialect):
    """The suggestion never raises; the model layer raises from the answer."""
    answers = [
        dialect.suggest_upsert(UpsertRequest(action=ConflictAction.DO_NOTHING)),
        dialect.suggest_upsert(
            UpsertRequest(action=ConflictAction.DO_UPDATE, update_columns=("a",))
        ),
        dialect.suggest_upsert(
            UpsertRequest(action=ConflictAction.DO_NOTHING, object_kind=ObjectKind.VIEW)
        ),
    ]

    for answer in answers:
        assert isinstance(answer, UpsertSuggestion)
        assert answer.status is SuggestionAnswerStatus.REFUSED
        assert answer.reason


def test_a_view_is_refused_as_not_assumed_writable(dialect):
    answer = dialect.suggest_upsert(
        UpsertRequest(action=ConflictAction.DO_NOTHING, object_kind=ObjectKind.VIEW)
    )

    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.mechanism is None
    assert answer.target_mode is None
    assert answer.alternatives == (UpsertFallback.WRITABLE_OBJECT,)
    assert answer.reason == _NOT_WRITABLE_REASON


def test_a_view_is_refused_before_the_action_is_read(dialect):
    """A ``DO_UPDATE`` on a view gets the writable-object refusal, not MERGE."""
    answer = dialect.suggest_upsert(
        UpsertRequest(
            action=ConflictAction.DO_UPDATE,
            target=("owner", "key"),
            update_columns=("a",),
            object_kind=ObjectKind.VIEW,
        )
    )

    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.alternatives == (UpsertFallback.WRITABLE_OBJECT,)
    assert answer.reason == _NOT_WRITABLE_REASON
