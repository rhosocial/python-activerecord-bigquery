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
BigQuery sessions make a session's own writes visible to its later reads, so an
insert follow-up needs no explicit transaction; an update or delete follow-up
shares the write's transaction, which is what makes the refreshed row and the
pre-delete row the ones the write actually touched. A table with no identifying
key gets the plain "writable, nothing returned" answer; a view is not assumed
writable at all.

As a suggestion, this module answers policy only: it renders no SQL and reads
no database. The class satisfies the core ``DMLReturningSuggestionSupport``
protocol structurally; it is composed into ``BigQueryDialect`` after
``SQLDialectBase`` so no protocol placeholder can shadow the base constructor.
"""

from typing import Optional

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
    follow_up_read,
)

__all__ = ["BigQueryDMLReturningSuggestionMixin"]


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


def _has_single_generated_integer_key(primary_key: Optional[PrimaryKeyShape]) -> bool:
    """Whether ``last_insert_id`` can stand for the new row's key."""
    if primary_key is None:
        return False
    return len(primary_key.columns) == 1 and primary_key.integer and primary_key.database_generated


def _last_insert_id_plan(bulk: bool) -> DMLReturningSuggestion:
    return DMLReturningSuggestion(
        writable=True,
        mechanism=ReturningMechanism.LAST_INSERT_ID,
        result=ReturningResult.SCALAR,
        columns=ReturningColumns.PRIMARY_KEY_ONLY,
        value_type=ReturningValueType.INTEGER,
        scope=ReturningScope.FIRST_OF_BATCH if bulk else ReturningScope.SINGLE,
        consistency=ReturningConsistency.NONE,
    )


def _follow_up_plan(
    key_source: FollowUpKeySource,
    *,
    timing: FollowUpTiming,
    consistency: ReturningConsistency,
) -> DMLReturningSuggestion:
    """A single-row read-back whose recipe matches its declared consistency."""
    return DMLReturningSuggestion(
        writable=True,
        mechanism=ReturningMechanism.FOLLOW_UP,
        result=ReturningResult.ROW,
        columns=ReturningColumns.ANY,
        value_type=ReturningValueType.ANY,
        scope=ReturningScope.SINGLE,
        consistency=consistency,
        follow_up=follow_up_read(key_source, timing=timing, consistency=consistency),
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
            return _NOT_WRITABLE

        if request.operation is DMLOperation.INSERT:
            if _has_single_generated_integer_key(request.primary_key):
                return _last_insert_id_plan(request.bulk)
            if request.caller_key:
                return _follow_up_plan(
                    FollowUpKeySource.PRIMARY_KEY,
                    timing=FollowUpTiming.AFTER_WRITE,
                    consistency=ReturningConsistency.SAME_SESSION,
                )
            if request.natural_key:
                return _follow_up_plan(
                    FollowUpKeySource.NATURAL_KEY,
                    timing=FollowUpTiming.AFTER_WRITE,
                    consistency=ReturningConsistency.SAME_SESSION,
                )
            return _NO_RETURN

        if request.operation is DMLOperation.UPDATE:
            key_source = (
                FollowUpKeySource.PRIMARY_KEY
                if request.caller_key
                else FollowUpKeySource.WRITE_PREDICATE
            )
            return _follow_up_plan(
                key_source,
                timing=FollowUpTiming.AFTER_WRITE,
                consistency=ReturningConsistency.SAME_TRANSACTION,
            )

        # DELETE: a later read cannot find the row, so the read must run first.
        key_source = (
            FollowUpKeySource.PRIMARY_KEY
            if request.caller_key
            else FollowUpKeySource.WRITE_PREDICATE
        )
        return _follow_up_plan(
            key_source,
            timing=FollowUpTiming.BEFORE_WRITE,
            consistency=ReturningConsistency.SAME_TRANSACTION,
        )
