# src/rhosocial/activerecord/backend/impl/bigquery/mixins/merge.py
"""BigQuery's MERGE domain.

``MERGE`` is a statement in GoogleSQL; this switch says so. It lived in
``capabilities.py`` until the dialect refactor, which resolved it to
``bigquery:capabilities`` -- a catch-all that named no domain.
"""


class BigQueryMergeMixin:
    """BigQuery's MERGE answer."""

    #: No group-level gate of its own: the MERGE renderer and its gate
    #: validator live in the shared ``merge_statement`` group. This class keeps
    #: the backend's legacy total answer.
    __capability_gate__ = False

    def supports_merge(self) -> bool:
        return True


__all__ = ["BigQueryMergeMixin"]
