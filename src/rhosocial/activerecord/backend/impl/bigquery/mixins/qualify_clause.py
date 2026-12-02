# src/rhosocial/activerecord/backend/impl/bigquery/mixins/qualify_clause.py
"""BigQuery's QUALIFY domain.

``QUALIFY`` filters on a window function's result. The switch says the clause
exists. It lived in ``capabilities.py`` until the dialect refactor, which
resolved it to ``bigquery:capabilities`` -- a catch-all that named no domain.
"""


class BigQueryQualifyClauseMixin:
    """BigQuery's QUALIFY answer."""

    def supports_qualify_clause(self) -> bool:
        return True


__all__ = ["BigQueryQualifyClauseMixin"]
