# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/batch_limits_suggestion.py
"""BigQuery's static batch dimensions.

GoogleSQL bounds the number of query parameters one query may carry at 10,000
("Maximum number of GoogleSQL query parameters", *Quotas and limits*, BigQuery
documentation, https://cloud.google.com/bigquery/quotas#max_standard_sql_query_parameters,
read 2026-12-05). The limit is a hard count, not a byte budget: a statement is
rejected for carrying 10,001 parameters whatever its text. Every bound value in
a multi-row ``INSERT`` is one parameter, so this ceiling is the dimension the
dialect can state statically, and ``rows_per_batch`` divides it by the
parameters one row contributes.

The query-length limits on the same page bound formatted size, not row count, so
they are deliberately not translated into a row cap. The first of them is a
character count and therefore the one the formatted-length dimension answers:

* "Maximum SQL query character length" is 1,024k characters
  (https://cloud.google.com/bigquery/quotas#max_sql_query_character_length) --
  read as 1024 x 1024 characters, the quota page's ``k``, and declared as
  ``max_sql_length``: the execution boundary sees the formatted text and warns
  past that length, which is a fact this dialect can state where no row cap
  could;
* "Maximum unresolved GoogleSQL query length" is 1 MB
  (https://cloud.google.com/bigquery/quotas#max_unresolved_standard_sql_query_length);
* "Maximum resolved legacy and GoogleSQL query length" is 12 MB
  (https://cloud.google.com/bigquery/quotas#max_resolved_query_length).

The remaining two are byte budgets over a stage this layer does not see
(unresolved / resolved query text), so they stay undeclared: a dimension that
cannot be observed cannot be warned against honestly.

How many rows fit under those limits depends on the formatted statement's
identifier lengths, literal formatting and whitespace, so no static rows-per-
statement follows from them. BigQuery documents no per-statement row cap either,
which leaves ``max_rows`` and ``default_rows`` unset.

The local goccy emulator does not enforce the parameter ceiling: it accepted a
request declaring 10,001 parameters (one referenced), so it cannot corroborate
the documented number. The answer follows the service documentation alone.
"""

from rhosocial.activerecord.backend.suggestion.definitions.batch_limits import (
    BatchLimitsRequest,
    BatchLimitsSuggestion,
    BatchLimitStrategy,
    BatchOperationKind,
)
from rhosocial.activerecord.backend.suggestion.definitions.property import (
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)

#: "Maximum SQL query character length", 1,024k characters with the quota
#: page's k = 1024.
BIGQUERY_MAX_SQL_LENGTH = 1024 * 1024

#: "Maximum number of GoogleSQL query parameters".
BIGQUERY_MAX_PARAMETERS = 10000

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_BATCH_LIMITS_REQUEST = BatchLimitsRequest()


class BigQueryBatchLimitsSuggestionMixin:
    """Answer the parameter budget one BigQuery statement has."""

    def suggest_batch_limits(
        self, request: BatchLimitsRequest = _DEFAULT_BATCH_LIMITS_REQUEST
    ) -> BatchLimitsSuggestion:
        limit = BIGQUERY_MAX_PARAMETERS
        honoured = ["max_parameters", "max_sql_length"]
        reasons = {
            "max_rows": "BigQuery documents no per-statement row cap",
            "default_rows": "BigQuery suggests no default batch size",
        }
        if request.row_count is not None:
            honoured.append("rows_per_statement")
        else:
            reasons["rows_per_statement"] = (
                "the request supplied no row_count to size a statement from"
            )
        reports = suggestion_property_reports(
            [property_.value for property_ in request.requested],
            honoured,
            reasons,
        )
        capacity = limit // request.parameters_per_row if request.parameters_per_row > 0 else None
        over_parameters = (
            capacity is not None and request.row_count is not None and request.row_count > capacity
        )
        over_length = (
            request.sql_length is not None and request.sql_length > BIGQUERY_MAX_SQL_LENGTH
        )
        if over_parameters or over_length:
            alternatives = [BatchLimitStrategy.SMALLER_BATCH]
            if request.operation in (
                BatchOperationKind.SELECT_IN,
                BatchOperationKind.DELETE,
            ):
                alternatives.append(BatchLimitStrategy.LITERAL_IN_LIST)
            if over_parameters:
                reason = (
                    f"{request.row_count} rows x {request.parameters_per_row} "
                    f"parameters exceeds BigQuery's {limit}-parameter budget"
                )
            else:
                reason = (
                    f"{request.sql_length} characters exceeds BigQuery's "
                    f"{BIGQUERY_MAX_SQL_LENGTH}-character statement budget"
                )
            return BatchLimitsSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=tuple(alternatives),
                reason=reason,
                property_reports=suggestion_property_reports(
                    [property_.value for property_ in request.requested],
                    [],
                    {property_.value: reason for property_ in request.requested},
                ),
            )
        rows_per_statement = capacity
        if request.row_count is not None:
            rows_per_statement = (
                request.row_count if capacity is None else min(capacity, request.row_count)
            )
        return BatchLimitsSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            max_parameters=limit,
            max_sql_length=BIGQUERY_MAX_SQL_LENGTH,
            rows_per_statement=rows_per_statement,
            property_reports=reports,
        )


__all__ = [
    "BigQueryBatchLimitsSuggestionMixin",
    "BIGQUERY_MAX_PARAMETERS",
    "BIGQUERY_MAX_SQL_LENGTH",
]
