# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/_common.py
"""Shared value builders for BigQuery's partition suggestion mixins.

The ``suggest_partition_*`` mixins are split one-per-operation, but they all
answer with one of the same three shapes: a valued answer carrying an
expression chain, an absent answer for which no statement is necessary, and an
absent refusal that names the partition operations BigQuery offers instead.

These helpers only assemble a choice the mixin already made (status, state,
operations, alternatives and honoured properties) into the one frozen value
class of the operation. A reason for a property that was not honoured belongs
on that property's report, never on the value itself.
"""

from __future__ import annotations

from typing import Any

from ....suggestion import (
    PartitionOperation,
    SuggestionAnswerStatus,
    SuggestionValueState,
    partition_property_reports,
)

__all__ = ["_no_action", "_refused", "_valued"]


def _valued(
    request: Any,
    suggestion_class: Any,
    operations: Any,
    honoured: Any = (),
    reasons: Any = None,
) -> Any:
    """Build one operation's satisfied, valued answer."""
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
    """Build a satisfied answer for which no statement is necessary."""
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
    """Build an absent refusal whose alternatives are partition operations.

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
