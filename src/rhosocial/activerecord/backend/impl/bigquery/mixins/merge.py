# src/rhosocial/activerecord/backend/impl/bigquery/mixins/merge.py
"""BigQuery's MERGE domain.

``MERGE`` is a statement in GoogleSQL; this switch says so. It lived in
``capabilities.py`` until the dialect refactor, which resolved it to
``bigquery:capabilities`` -- a catch-all that named no domain.
"""


class BigQueryMergeMixin:
    """BigQuery's MERGE answer."""

    def supports_merge(self) -> bool:
        return True


__all__ = ["BigQueryMergeMixin"]
