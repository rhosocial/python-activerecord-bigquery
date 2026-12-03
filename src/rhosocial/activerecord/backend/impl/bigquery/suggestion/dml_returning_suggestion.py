# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/dml_returning_suggestion.py
"""BigQuery's answer to "how does an INSERT hand the new record back".

BigQuery exposes none of the immediate mechanisms:

* no DML ``RETURNING`` clause -- an ``INSERT`` statement answers with the
  affected-row count only;
* no ``LAST_INSERT_ID()`` session function;
* no auto-increment column whose generated value could be read back.

So a caller that needs the inserted row falls back to a follow-up ``SELECT``
keyed by a unique value it already knows (a natural key or a caller-supplied
primary key). BigQuery supports multi-statement transactions
(``BEGIN TRANSACTION ... COMMIT TRANSACTION``), and a read issued inside that
transaction sees the row the same transaction inserted, so the follow-up read
is marked ``SAME_TRANSACTION``. A table with no unique key to read by gets the
plain "writable, nothing returned" answer; a view is not assumed writable at
all.

As a suggestion, this module answers policy only: it renders no SQL and reads
no database. The class implements the core ``DMLReturningSuggestionSupport``
protocol; it is composed into ``BigQueryDialect`` after ``SQLDialectBase``
because a protocol carries its own ``__init__`` and must not shadow the base
constructor. The concrete method still wins over the protocol's ``...`` body:
the stub lives in the class this mixin inherits from, and the override here is
what the dialect resolves.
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
from rhosocial.activerecord.backend.suggestion.protocols import (
    DMLReturningSuggestionSupport,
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


class BigQueryDMLReturningSuggestionMixin(DMLReturningSuggestionSupport):
    """BigQuery's insert-return plan: follow-up read by key, or nothing.

    No branch consults ``supports_returning_insert()``: BigQuery declares that
    probe ``False`` and has no ``last_insert_id``, so the only possible
    mechanisms are the transactional follow-up read and the explicit "none".
    """

    def suggest_dml_returning(self, request: DMLReturningRequest) -> DMLReturningSuggestion:
        """Answer how the caller obtains the new row, keyed by the request."""
        if request.object_kind is ObjectKind.VIEW:
            return _NOT_WRITABLE
        if request.natural_key or request.caller_key:
            return _FOLLOW_UP
        return _NO_RETURN
