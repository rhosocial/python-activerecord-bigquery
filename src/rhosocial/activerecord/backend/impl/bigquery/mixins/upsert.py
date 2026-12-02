# src/rhosocial/activerecord/backend/impl/bigquery/mixins/upsert.py
"""BigQuery's upsert domain.

GoogleSQL spells an upsert as ``MERGE``; the framework's upsert layer asks
this switch before choosing between the dialect's statement and a refusal. It
lived in ``capabilities.py`` until the dialect refactor, which resolved it to
``bigquery:capabilities`` -- a catch-all that named no domain.
"""


class BigQueryUpsertMixin:
    """BigQuery's upsert answer."""

    #: No group-level gate of its own: the upsert layer and its gate live in
    #: the shared ``upsert`` group.
    __capability_gate__ = False

    def supports_upsert(self) -> bool:
        return True


__all__ = ["BigQueryUpsertMixin"]
