# src/rhosocial/activerecord/backend/impl/bigquery/mixins/truncate.py
"""BigQuery's TRUNCATE domain.

``TRUNCATE TABLE`` is a statement in GoogleSQL; truncating views, materialized
views, models and external tables is not supported, but the table statement
itself is. Both switches lived in ``capabilities.py`` until the dialect refactor,
which resolved them to ``bigquery:capabilities`` -- a catch-all that named no
domain.
"""


class BigQueryTruncateMixin:
    """BigQuery's TRUNCATE answers."""

    #: No group-level gate of its own: the TRUNCATE formatter and its gate
    #: validator live in the shared ``truncate`` group, whose check reads this
    #: answer and the keyword answer below.
    __capability_gate__ = False

    def supports_truncate(self) -> bool:
        """Whether ``TRUNCATE TABLE`` is supported.

        ``True``: the DML reference documents
        ``TRUNCATE TABLE [[project_name.]dataset_name.]table_name``; truncating
        views, materialized views, models and external tables is not supported,
        but the table statement itself is. Declared here because core's
        ``format_truncate_statement`` now consults the probe; the answer keeps
        the statement reachable and is this dialect's own.

        Reference (fetched 2026-10-08):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/dml-syntax#truncate_table_statement
        """
        return True

    def supports_truncate_table_keyword(self) -> bool:
        return True


__all__ = ["BigQueryTruncateMixin"]
