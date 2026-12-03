# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/dml_returning_suggestion.py
"""BigQuery's answer to "how does an INSERT hand the new record back".

BigQuery exposes no DML ``RETURNING`` clause; an ``INSERT`` answers with the
affected-row count only. It also has no real ``LAST_INSERT_ID()`` session
function and no auto-increment column. The backend nevertheless fills a
single-column, database-generated integer key itself (``MAX(pk) + 1``) and
reports the first value through ``QueryResult.last_insert_id``; that is
best-effort and intended for single-writer workloads, but it is the mechanism
the write path actually has.

Every other table falls back to a follow-up ``SELECT`` keyed by a unique value
the caller already knows (a natural key or a caller-supplied primary key).
BigQuery supports multi-statement transactions
(``BEGIN TRANSACTION ... COMMIT TRANSACTION``), and a read issued inside that
transaction sees the row the same transaction inserted, so the follow-up read
is marked ``SAME_TRANSACTION``. A table with no unique key to read by gets the
plain "writable, nothing returned" answer; a view is not assumed writable at
all.

As a suggestion, this module answers policy only: it renders no SQL and reads
no database. The class satisfies the core ``DMLReturningSuggestionSupport``
protocol structurally; it is composed into ``BigQueryDialect`` after
``SQLDialectBase`` so no protocol placeholder can shadow the base constructor.
"""

from rhosocial.activerecord.backend.suggestion.definitions import (
    DMLReturningRequest,
    DMLReturningSuggestion,
    ObjectKind,
    ReturningColumns,
    ReturningConsistency,
    ReturningMechanism,
    ReturningResult,
    ReturningScope,
    ReturningValueType,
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

# Table with a key to read the new row back by, inside the same transaction.
_FOLLOW_UP = DMLReturningSuggestion(
    writable=True,
    mechanism=ReturningMechanism.FOLLOW_UP,
    result=ReturningResult.ROW,
    columns=ReturningColumns.ANY,
    value_type=ReturningValueType.ANY,
    scope=ReturningScope.SINGLE,
    consistency=ReturningConsistency.SAME_TRANSACTION,
)

# Table with no key: the insert succeeds, but nothing can be handed back.
_NO_RETURN = DMLReturningSuggestion(
    writable=True,
    mechanism=ReturningMechanism.NONE,
    result=ReturningResult.NONE,
    columns=ReturningColumns.NONE,
    value_type=ReturningValueType.NONE,
    scope=ReturningScope.NONE,
    consistency=ReturningConsistency.NONE,
)


class BigQueryDMLReturningSuggestionMixin:
    """BigQuery's insert-return plan: generated integer key, follow-up, or none.

    No branch consults ``supports_returning_insert()``: BigQuery declares that
    probe ``False``. The generated-key branch describes the backend's best-effort
    ``MAX(pk) + 1`` fill and the ``last_insert_id`` it reports.
    """

    def suggest_dml_returning(self, request: DMLReturningRequest) -> DMLReturningSuggestion:
        """Answer how the caller obtains the new row, keyed by the request."""
        if request.object_kind is ObjectKind.VIEW:
            return _NOT_WRITABLE

        primary_key = request.primary_key
        if (
            primary_key is not None
            and len(primary_key.columns) == 1
            and primary_key.integer
            and primary_key.database_generated
        ):
            return DMLReturningSuggestion(
                writable=True,
                mechanism=ReturningMechanism.LAST_INSERT_ID,
                result=ReturningResult.SCALAR,
                columns=ReturningColumns.PRIMARY_KEY_ONLY,
                value_type=ReturningValueType.INTEGER,
                scope=(
                    ReturningScope.FIRST_OF_BATCH
                    if request.bulk
                    else ReturningScope.SINGLE
                ),
                consistency=ReturningConsistency.NONE,
            )

        if request.natural_key or request.caller_key:
            return _FOLLOW_UP
        return _NO_RETURN
