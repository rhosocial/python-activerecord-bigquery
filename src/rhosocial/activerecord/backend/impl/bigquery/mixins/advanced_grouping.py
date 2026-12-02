# src/rhosocial/activerecord/backend/impl/bigquery/mixins/advanced_grouping.py
"""BigQuery's advanced-grouping domain.

``GROUPING SETS``, ``CUBE`` and ``ROLLUP`` are one domain in the vocabulary;
this switch says the dialect has it. It lived in ``capabilities.py`` until the
dialect refactor, which resolved it to ``bigquery:capabilities`` -- a catch-all
that named no domain.
"""


class BigQueryAdvancedGroupingMixin:
    """BigQuery's advanced-grouping answer."""

    def supports_advanced_grouping(self) -> bool:
        return True


__all__ = ["BigQueryAdvancedGroupingMixin"]
