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

The query-length limits on the same page bound rendered size, not row count, so
they are deliberately not translated into a row cap. The first of them is a
character count and therefore the one the rendered-length dimension answers:

* "Maximum SQL query character length" is 1,024k characters
  (https://cloud.google.com/bigquery/quotas#max_sql_query_character_length) --
  read as 1024 x 1024 characters, the quota page's ``k``, and declared as
  ``max_sql_length``: the execution boundary sees the rendered text and warns
  past that length, which is a fact this dialect can state where no row cap
  could be;
* "Maximum unresolved GoogleSQL query length" is 1 MB
  (https://cloud.google.com/bigquery/quotas#max_unresolved_standard_sql_query_length);
* "Maximum resolved legacy and GoogleSQL query length" is 12 MB
  (https://cloud.google.com/bigquery/quotas#max_resolved_query_length).

The remaining two are byte budgets over a stage this layer does not see
(unresolved / resolved query text), so they stay undeclared: a dimension that
cannot be observed cannot be warned against honestly.

How many rows fit under those limits depends on the rendered statement's
identifier lengths, literal formatting and whitespace, so no static rows-per-
statement follows from them. BigQuery documents no per-statement row cap either,
which leaves ``max_rows`` and ``default_rows`` unset.

The local goccy emulator does not enforce the parameter ceiling: it accepted a
request declaring 10,001 parameters (one referenced), so it cannot corroborate
the documented number. The answer follows the service documentation alone.
"""

from ....suggestion import BatchLimitsSuggestion

#: "Maximum SQL query character length", 1,024k characters with the quota
#: page's k = 1024.
BIGQUERY_MAX_SQL_LENGTH = 1024 * 1024


class BigQueryBatchLimitsSuggestionMixin:
    """Answer the parameter budget one BigQuery statement has."""

    def suggest_batch_limits(self) -> BatchLimitsSuggestion:
        return BatchLimitsSuggestion(
            max_parameters=10000,
            max_sql_length=BIGQUERY_MAX_SQL_LENGTH,
        )


__all__ = ["BigQueryBatchLimitsSuggestionMixin"]
