# src/rhosocial/activerecord/backend/impl/bigquery/mixins/generated_column.py
"""BigQuery's generated-column domain.

BigQuery generated columns are always stored: ``GENERATED ALWAYS AS (...)``
materialises the value, and there is no ``VIRTUAL`` modifier. The three switches
answer that family. They lived in ``capabilities.py`` until the dialect refactor,
which resolved them to ``bigquery:capabilities`` -- a catch-all that named no
domain.
"""


class BigQueryGeneratedColumnMixin:
    """BigQuery's generated-column answers."""

    #: No group-level master gate: generated / stored / virtual answer
    #: independent questions, and this module renders nothing of its own.
    __capability_gate__ = False

    def supports_generated_columns(self) -> bool:
        """BigQuery supports GENERATED ALWAYS AS columns."""
        return True

    def supports_stored_generated_columns(self) -> bool:
        """BigQuery generated columns are always stored."""
        return True

    def supports_virtual_generated_columns(self) -> bool:
        """BigQuery does not support VIRTUAL generated columns."""
        return False


__all__ = ["BigQueryGeneratedColumnMixin"]
