# src/rhosocial/activerecord/backend/impl/bigquery/mixins/explain.py
"""BigQuery's EXPLAIN domain: every probe answers no.

BigQuery has no ``EXPLAIN`` statement: a plan is obtained by submitting the
job with ``dryRun=True``, which returns statistics for the query rather than a
plan row set. There is therefore no ``EXPLAIN FORMAT`` to switch on and none of
its option spellings exist, so every probe answers ``False`` and the generic
formatter refuses each requested option by name.

These were declared together in ``capabilities.py`` -- with the rest of the
backend's capabilities -- until the dialect refactor, which resolved them to
``bigquery:capabilities``. They are one domain and now sit on their own module.
"""


class BigQueryExplainMixin:
    """BigQuery's EXPLAIN refusal: one answer, many spellings."""

    #: No group-level master gate: each option probe answers its own question,
    #: and core's explain formatter refuses each requested option by name.
    __capability_gate__ = False

    def supports_explain(self) -> bool:
        return False

    def supports_explain_plan(self) -> bool:
        return False

    def supports_explain_analyze(self) -> bool:
        return False

    def supports_explain_verbose(self) -> bool:
        return False

    def supports_explain_costs(self) -> bool:
        return False

    def supports_explain_buffers(self) -> bool:
        return False

    def supports_explain_timing(self) -> bool:
        return False

    def supports_explain_settings(self) -> bool:
        return False

    def supports_explain_wal(self) -> bool:
        return False

    def supports_explain_format_text(self) -> bool:
        return False

    def supports_explain_format_json(self) -> bool:
        return False

    def supports_explain_format_xml(self) -> bool:
        return False

    def supports_explain_format_yaml(self) -> bool:
        return False

    def supports_explain_format_tree(self) -> bool:
        return False

    def supports_explain_format_traditional(self) -> bool:
        return False


__all__ = ["BigQueryExplainMixin"]
