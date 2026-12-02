# src/rhosocial/activerecord/backend/impl/bigquery/mixins/window.py
"""BigQuery's window-function domain.

Two switches: window functions exist, and a frame clause is part of their
grammar. They lived in ``capabilities.py`` until the dialect refactor, which
resolved them to ``bigquery:capabilities`` -- a catch-all that named no domain.
"""


class BigQueryWindowMixin:
    """BigQuery's window-function answers."""

    #: No group-level master gate: window functions and the frame clause are
    #: separate questions.
    __capability_gate__ = False

    def supports_window_functions(self) -> bool:
        return True

    def supports_window_frame_clause(self) -> bool:
        return True


__all__ = ["BigQueryWindowMixin"]
