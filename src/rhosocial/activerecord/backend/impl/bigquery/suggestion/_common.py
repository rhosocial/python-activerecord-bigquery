# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/_common.py
"""Shared value creators for BigQuery's partition and ALTER suggestion mixins.

The ``suggest_partition_*`` and ``suggest_alter_*`` mixins are split
one-per-operation, but each family answers with the same small set of shapes: a
valued answer carrying an expression chain, an absent answer for which no
statement is necessary, and an absent refusal that names the route BigQuery
offers instead (a partition operation, another ALTER operation, or a
``ChangePointFallback``).

These helpers only assemble a choice the mixin already made (status, state,
operations/steps, alternatives and honoured properties) into the one frozen
value class of the operation. A reason for a property that was not honoured
belongs on that property's report, never on the value itself.
"""

from __future__ import annotations

from typing import Any

from ....expression.statements import ColumnDefaultConstraint
from ....suggestion import (
    ChangePointFallback,
    PartitionOperation,
    SuggestionAnswerStatus,
    SuggestionValueState,
    chain_advisories,
    dialect_transactional_ddl,
    failure_policy,
    partition_property_reports,
    suggestion_property_reports,
)

__all__ = [
    "_no_action",
    "_refused",
    "_valued",
    "_alter_absent",
    "_alter_refused",
    "_alter_valued",
    "_column_default",
]


def _column_default(declaration: Any) -> Any:
    """The column's default as ``(present, value)``, read from its constraints."""
    for constraint in declaration.constraints:
        if isinstance(constraint.branch, ColumnDefaultConstraint):
            return True, constraint.branch.value
    return False, None


def _valued(
    request: Any,
    suggestion_class: Any,
    operations: Any,
    honoured: Any = (),
    reasons: Any = None,
) -> Any:
    """Create one operation's satisfied, valued answer."""
    report_reasons = {
        name: "BigQuery cannot honour this property for the requested operation"
        for name in request.requested
    }
    report_reasons.update(reasons or {})
    return suggestion_class(
        status=SuggestionAnswerStatus.SATISFIED,
        state=SuggestionValueState.VALUED,
        operations=tuple(operations),
        property_reports=partition_property_reports(request.requested, honoured, report_reasons),
    )


def _no_action(
    request: Any,
    suggestion_class: Any,
    honoured: Any = (),
    reasons: Any = None,
) -> Any:
    """Create a satisfied answer for which no statement is necessary."""
    report_reasons = {
        name: "BigQuery cannot honour this property for the requested operation"
        for name in request.requested
    }
    report_reasons.update(reasons or {})
    return suggestion_class(
        status=SuggestionAnswerStatus.SATISFIED,
        state=SuggestionValueState.ABSENT,
        property_reports=partition_property_reports(request.requested, honoured, report_reasons),
    )


def _refused(
    request: Any,
    suggestion_class: Any,
    alternatives: Any = None,
    honoured: Any = (),
    reasons: Any = None,
) -> Any:
    """Create an absent refusal whose alternatives are partition operations.

    Omitting ``alternatives`` means "ask for this operation again with the
    missing or corrected input". A mixin passes an explicit tuple when
    BigQuery has a different operation to offer for the same intent.
    """
    if alternatives is None:
        alternatives = (request.operation,)
    report_reasons = {
        name: "BigQuery cannot honour this property for the requested operation"
        for name in request.requested
    }
    report_reasons.update(reasons or {})
    return suggestion_class(
        status=SuggestionAnswerStatus.REFUSED,
        state=SuggestionValueState.ABSENT,
        alternatives=tuple(PartitionOperation(item) for item in alternatives),
        property_reports=partition_property_reports(request.requested, honoured, report_reasons),
    )


def _alter_reports(request: Any, honoured: Any = (), reasons: Any = None) -> Any:
    """One ALTER property report per requested name, with a reason for each miss."""
    report_reasons = {
        name: "BigQuery cannot honour this property for the requested operation"
        for name in request.requested
    }
    report_reasons.update(reasons or {})
    return suggestion_property_reports(request.requested, honoured, report_reasons)


def _alter_absent(
    request: Any,
    suggestion_class: Any,
    honoured: Any = (),
    reasons: Any = None,
    requires_data: bool = False,
    rebuild: Any = None,
) -> Any:
    """Create a satisfied ALTER answer for which no statement is necessary."""
    return suggestion_class(
        status=SuggestionAnswerStatus.SATISFIED,
        state=SuggestionValueState.ABSENT,
        property_reports=_alter_reports(request, honoured, reasons),
        requires_data=requires_data,
        rebuild=rebuild,
    )


def _alter_refused(
    request: Any,
    suggestion_class: Any,
    reason: str,
    alternatives: Any = (),
    fallbacks: Any = (),
    honoured: Any = (),
    reasons: Any = None,
    requires_data: bool = False,
    rebuild: Any = None,
) -> Any:
    """Create an absent ALTER refusal that names a typed route and a reason.

    With neither an alternative operation nor a fallback supplied, the
    refusal points at ``MIGRATION``: the caller has to take the change out of
    this statement.
    """
    alternatives = tuple(alternatives)
    fallbacks = tuple(fallbacks) or (() if alternatives else (ChangePointFallback.MIGRATION,))
    return suggestion_class(
        status=SuggestionAnswerStatus.REFUSED,
        state=SuggestionValueState.ABSENT,
        alternatives=alternatives,
        fallbacks=fallbacks,
        reason=reason,
        property_reports=_alter_reports(request, honoured, reasons),
        requires_data=requires_data,
        rebuild=rebuild,
    )


def _alter_valued(
    backend: Any,
    request: Any,
    suggestion_class: Any,
    steps: Any,
    honoured: Any = None,
    reasons: Any = None,
    requires_data: bool = False,
    rebuild: Any = None,
) -> Any:
    """Create one operation's satisfied, valued ALTER answer.

    ``failure_policy`` and the advisories follow the dialect's own
    transactional-DDL promise: a job-based chain still runs, it only cannot
    promise a rollback.
    """
    steps = tuple(steps)
    transactional = dialect_transactional_ddl(backend)
    return suggestion_class(
        status=SuggestionAnswerStatus.SATISFIED,
        state=SuggestionValueState.VALUED,
        steps=steps,
        property_reports=_alter_reports(
            request,
            request.requested if honoured is None else honoured,
            reasons,
        ),
        failure_policy=failure_policy(transactional, len(steps)),
        advisories=chain_advisories(transactional, len(steps)),
        requires_data=requires_data,
        rebuild=rebuild,
    )
