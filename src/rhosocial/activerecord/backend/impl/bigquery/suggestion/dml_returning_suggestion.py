# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/dml_returning_suggestion.py
"""BigQuery's answer to "how does a write hand its row back".

BigQuery exposes no DML ``RETURNING`` clause; an ``INSERT`` answers with the
affected-row count only. It also has no real ``LAST_INSERT_ID()`` session
function and no auto-increment column. The backend nevertheless fills a
single-column, database-generated integer key itself (``MAX(pk) + 1``) and
reports the first value through ``QueryResult.last_insert_id``; that is
best-effort and intended for single-writer workloads, but it is the mechanism
the write path actually has.

Every other write falls back to a follow-up ``SELECT``. The answer is
operation-aware:

* ``INSERT`` and ``UPDATE`` read after the write: the row exists, and the read
  refreshes the instance from the stored values.
* ``DELETE`` reads before the write, because once the statement commits the
  row cannot be found. A ``DELETE`` is never offered an after-write read.

An ``INSERT`` follow-up read is by a unique value the caller already knows (a
natural key or a caller-supplied primary key); an ``UPDATE`` or ``DELETE`` one
is by the primary key, or by the write predicate when the caller supplied none.
Every follow-up read shares the write's transaction. BigQuery runs a
multi-statement transaction under snapshot isolation and aborts it when a
concurrent update touches the same table, so the read observes exactly the
version the write produced: an insert/update read refreshes from the written
row, and a delete pre-read sees the row the delete is about to remove. The
snapshot already holds the row still, so the plan takes no row lock. A table
with no identifying key gets the plain "writable, nothing returned" answer; a
view is not assumed writable at all.

Every answer reports, for each of the six request facts, whether the plan
honours it, and a refusal additionally names the mechanisms this dialect does
offer. A property is honoured only when the plan is actually built from it; a
key that the plan does not read back by is reported as not honoured with the
reason, so an answer is never silently substituted for the one the caller asked
for.

As a suggestion, this module answers policy only: it renders no SQL and reads
no database. The class satisfies the core ``DMLReturningSuggestionSupport``
protocol structurally; it is composed into ``BigQueryDialect`` after
``SQLDialectBase`` so no protocol placeholder can shadow the base constructor.
"""

from dataclasses import replace
from typing import Dict, Iterable, Optional, Tuple

from rhosocial.activerecord.backend.suggestion.definitions import (
    BatchKeyLayout,
    DMLOperation,
    DMLReturningRequest,
    DMLReturningSuggestion,
    FollowUpKeySource,
    FollowUpLock,
    FollowUpTiming,
    ObjectKind,
    PrimaryKeyShape,
    ReturningColumns,
    ReturningConsistency,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
    ReturningValueType,
    SuggestionPropertyReport,
    follow_up_read,
    suggestion_property_reports,
)

__all__ = ["BigQueryDMLReturningSuggestionMixin"]

# Every request fact the plan must account for. The core request is a fixed
# shape, so every answer reports all six and says which ones it did not use.
_REQUEST_PROPERTIES = (
    "object_kind",
    "primary_key",
    "natural_key",
    "caller_key",
    "bulk",
    "operation",
)

# A view is refused outright: BigQuery's views are read-only.
_NOT_WRITABLE = DMLReturningSuggestion(
    writable=False,
    mechanism=ReturningMechanism.NONE,
    result=ReturningResult.NONE,
    columns=ReturningColumns.NONE,
    value_type=ReturningValueType.NONE,
    scope=ReturningScope.NONE,
    consistency=ReturningConsistency.NONE,
)

# Table with no key: the write succeeds, but nothing can be handed back.
_NO_RETURN = DMLReturningSuggestion(
    writable=True,
    mechanism=ReturningMechanism.NONE,
    result=ReturningResult.NONE,
    columns=ReturningColumns.NONE,
    value_type=ReturningValueType.NONE,
    scope=ReturningScope.NONE,
    consistency=ReturningConsistency.NONE,
)


def _reports(
    honoured: Iterable[str], reasons: Dict[str, str]
) -> Tuple[SuggestionPropertyReport, ...]:
    """Cover every request fact; a fact not in ``honoured`` needs a reason."""
    return suggestion_property_reports(_REQUEST_PROPERTIES, honoured, reasons)


def _key_reasons(
    request: DMLReturningRequest,
    *,
    primary_key: Optional[str] = None,
    natural_key: Optional[str] = None,
    caller_key: Optional[str] = None,
) -> Dict[str, str]:
    """Reasons for the key facts a plan does not read back by.

    ``None`` means the fact is honoured and needs no reason; the absent-flag
    case keeps the same wording the partition suggestions use.
    """
    reasons: Dict[str, str] = {}
    if primary_key is not None:
        reasons["primary_key"] = primary_key
    if natural_key is not None:
        reasons["natural_key"] = natural_key
    elif not request.natural_key:
        reasons["natural_key"] = "no natural key was supplied"
    if caller_key is not None:
        reasons["caller_key"] = caller_key
    elif not request.caller_key:
        reasons["caller_key"] = "no caller-supplied key was supplied"
    return reasons


def _bulk_reason(request: DMLReturningRequest, *, reads_one_row: bool) -> Dict[str, str]:
    """A batch request cannot be widened by an answer that reads one row."""
    if reads_one_row:
        if not request.bulk:
            return {}
        return {"bulk": "a follow-up read returns one row; the batch scope cannot be widened"}
    return {"bulk": "the write returns nothing, so no write scope can be answered"}


def _has_single_generated_integer_key(primary_key: Optional[PrimaryKeyShape]) -> bool:
    """Whether ``last_insert_id`` can stand for the new row's key."""
    if primary_key is None:
        return False
    return len(primary_key.columns) == 1 and primary_key.integer and primary_key.database_generated


def _view_refusal() -> DMLReturningSuggestion:
    """A view is read-only, so every request fact about the write is refused."""
    return replace(
        _NOT_WRITABLE,
        reason="a view is read-only; no DML statement can return a written row",
        alternatives=("write the view's base table instead",),
        property_reports=_reports(
            ("object_kind", "operation"),
            {
                "primary_key": (
                    "a view is not writable, so no key shape can identify a written row"
                ),
                "natural_key": ("a view is not writable, so no row is read back by a natural key"),
                "caller_key": ("a view is not writable, so no row is read back by a caller key"),
                "bulk": "a view is not writable, so the batch scope cannot be answered",
            },
        ),
    )


def _no_return(request: DMLReturningRequest) -> DMLReturningSuggestion:
    """The insert succeeds, but the new row has no key to be identified by."""
    if request.primary_key is None:
        primary_key_reason = "the table has no primary key to identify the new row with"
    else:
        primary_key_reason = (
            "the primary key is not a single database-generated integer and no caller "
            "key was supplied, so the new row cannot be identified"
        )
    alternatives = [
        "supply the caller key so the inserted row can be read back",
        "declare a natural key",
    ]
    if not _has_single_generated_integer_key(request.primary_key):
        alternatives.append("declare a single INTEGER database-generated primary key")
    return replace(
        _NO_RETURN,
        reason=(
            "the insert has no usable key: BigQuery does not generate INT64 keys, and "
            "no caller key or natural key was supplied"
        ),
        alternatives=tuple(alternatives),
        property_reports=_reports(
            ("object_kind", "operation"),
            _key_reasons(
                request,
                primary_key=primary_key_reason,
                natural_key="no natural key was supplied",
                caller_key="no caller-supplied key was supplied",
            )
            | _bulk_reason(request, reads_one_row=False),
        ),
    )


def _last_insert_id_plan(request: DMLReturningRequest) -> DMLReturningSuggestion:
    """The backend fills the key itself and reports it as a scalar."""
    return replace(
        DMLReturningSuggestion(
            writable=True,
            mechanism=ReturningMechanism.LAST_INSERT_ID,
            result=ReturningResult.SCALAR,
            columns=ReturningColumns.PRIMARY_KEY_ONLY,
            value_type=ReturningValueType.INTEGER,
            scope=ReturningScope.FIRST_OF_BATCH if request.bulk else ReturningScope.SINGLE,
            consistency=ReturningConsistency.NONE,
            batch_keys=BatchKeyLayout.FROM_FIRST if request.bulk else BatchKeyLayout.NONE,
        ),
        property_reports=_reports(
            ("object_kind", "primary_key", "bulk", "operation"),
            _key_reasons(
                request,
                natural_key=(
                    "last_insert_id reports the generated key without reading the row "
                    "back, so the natural key is not used"
                    if request.natural_key
                    else None
                ),
                caller_key=(
                    "last_insert_id reports the generated key without reading the row "
                    "back, so the caller key is not used"
                    if request.caller_key
                    else None
                ),
            ),
        ),
    )


def _follow_up_plan(
    request: DMLReturningRequest,
    key_source: FollowUpKeySource,
    *,
    timing: FollowUpTiming,
    consistency: ReturningConsistency,
    lock: FollowUpLock,
) -> DMLReturningSuggestion:
    """A single-row read-back whose recipe matches its declared consistency."""
    if key_source is FollowUpKeySource.PRIMARY_KEY:
        honoured = ("object_kind", "primary_key", "caller_key", "operation")
        reasons = _key_reasons(
            request,
            natural_key=(
                "the caller-supplied key takes precedence over the natural key"
                if request.natural_key
                else None
            ),
        )
    elif key_source is FollowUpKeySource.NATURAL_KEY:
        honoured = ("object_kind", "natural_key", "operation")
        reasons = _key_reasons(
            request,
            primary_key=(
                "the row is read back by the natural key, not by the primary key"
                if request.primary_key is not None
                else "the table has no primary key; the natural key identifies the row"
            ),
            caller_key=None,
        )
    else:
        honoured = ("object_kind", "operation")
        reasons = _key_reasons(
            request,
            primary_key=(
                "no caller key was supplied, so the write predicate identifies the row "
                "instead of the primary key"
                if request.primary_key is not None
                else "the table has no primary key; the write predicate identifies the row"
            ),
            natural_key=(
                "an UPDATE or DELETE is read back by the primary key or the write "
                "predicate, never by a natural key"
            ),
            caller_key=None,
        )
    if not request.bulk:
        honoured = honoured + ("bulk",)
    reasons.update(_bulk_reason(request, reads_one_row=True))
    return replace(
        DMLReturningSuggestion(
            writable=True,
            mechanism=ReturningMechanism.FOLLOW_UP,
            result=ReturningResult.ROW,
            columns=ReturningColumns.ANY,
            value_type=ReturningValueType.ANY,
            scope=ReturningScope.SINGLE,
            consistency=consistency,
            follow_up=follow_up_read(key_source, timing=timing, consistency=consistency, lock=lock),
        ),
        property_reports=_reports(honoured, reasons),
    )


class BigQueryDMLReturningSuggestionMixin:
    """BigQuery's DML-return plan: generated integer key, follow-up, or none.

    No branch consults ``supports_returning_insert()``: BigQuery declares that
    probe ``False``. The generated-key branch describes the backend's best-effort
    ``MAX(pk) + 1`` fill and the ``last_insert_id`` it reports.
    """

    def suggest_dml_returning(self, request: DMLReturningRequest) -> DMLReturningSuggestion:
        """Answer how the caller obtains the written row, keyed by the request."""
        if request.object_kind is ObjectKind.VIEW:
            return _view_refusal()

        if request.operation is DMLOperation.INSERT:
            if _has_single_generated_integer_key(request.primary_key):
                return _last_insert_id_plan(request)
            if request.caller_key:
                return _follow_up_plan(
                    request,
                    FollowUpKeySource.PRIMARY_KEY,
                    timing=FollowUpTiming.AFTER_WRITE,
                    consistency=ReturningConsistency.SAME_TRANSACTION,
                    lock=FollowUpLock.NONE,
                )
            if request.natural_key:
                return _follow_up_plan(
                    request,
                    FollowUpKeySource.NATURAL_KEY,
                    timing=FollowUpTiming.AFTER_WRITE,
                    consistency=ReturningConsistency.SAME_TRANSACTION,
                    lock=FollowUpLock.NONE,
                )
            return _no_return(request)

        if request.operation is DMLOperation.UPDATE:
            key_source = (
                FollowUpKeySource.PRIMARY_KEY
                if request.caller_key
                else FollowUpKeySource.WRITE_PREDICATE
            )
            return _follow_up_plan(
                request,
                key_source,
                timing=FollowUpTiming.AFTER_WRITE,
                consistency=ReturningConsistency.SAME_TRANSACTION,
                lock=FollowUpLock.NONE,
            )

        # DELETE: a later read cannot find the row, so the read must run first.
        key_source = (
            FollowUpKeySource.PRIMARY_KEY
            if request.caller_key
            else FollowUpKeySource.WRITE_PREDICATE
        )
        return _follow_up_plan(
            request,
            key_source,
            timing=FollowUpTiming.BEFORE_WRITE,
            consistency=ReturningConsistency.SAME_TRANSACTION,
            lock=FollowUpLock.NONE,
        )
