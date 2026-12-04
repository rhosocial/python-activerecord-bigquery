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
they are deliberately not translated into a row cap:

* "Maximum SQL query character length" is 1,024k characters
  (https://cloud.google.com/bigquery/quotas#max_sql_query_character_length);
* "Maximum unresolved GoogleSQL query length" is 1 MB
  (https://cloud.google.com/bigquery/quotas#max_unresolved_standard_sql_query_length);
* "Maximum resolved legacy and GoogleSQL query length" is 12 MB
  (https://cloud.google.com/bigquery/quotas#max_resolved_query_length).

How many rows fit under those limits depends on the rendered statement's
identifier lengths, literal formatting and whitespace, so no static rows-per-
statement follows from them. BigQuery documents no per-statement row cap either,
which leaves ``max_rows`` and ``default_rows`` unset.

The local goccy emulator does not enforce the parameter ceiling: it accepted a
request declaring 10,001 parameters (one referenced), so it cannot corroborate
the documented number. The answer follows the service documentation alone.
"""

from ....suggestion import BatchLimitsSuggestion


class BigQueryBatchLimitsSuggestionMixin:
    """Answer the parameter budget one BigQuery statement has."""

    def suggest_batch_limits(self) -> BatchLimitsSuggestion:
        return BatchLimitsSuggestion(max_parameters=10000)


__all__ = ["BigQueryBatchLimitsSuggestionMixin"]
