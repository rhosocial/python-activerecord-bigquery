# src/rhosocial/activerecord/backend/impl/bigquery/mixins/ddl_view.py
"""BigQuery's view-DDL domain.

One domain, one module: the five members are the view half of the DDL surface
(whether views exist, the two header qualifiers, the DROP qualifier, and the
formatter that refuses the mutually exclusive header pair). They lived in
``capabilities.py`` until the dialect refactor, which resolved them to
``bigquery:capabilities`` -- a catch-all that named no domain.

The module leaf is spelled as core spells the domain (``ddl_view``), so the
generic and the proprietary group names agree.
"""
from typing import Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.statements import (
        CreateViewStatement,
    )


class BigQueryViewMixin:
    """BigQuery's view-DDL answers and spelling."""

    #: A container: the view half of table DDL (existence, the header
    #: qualifiers, the DROP qualifier and the formatter) answers no single
    #: capability question.
    __capability_kind__ = "container"

    def supports_views(self) -> bool:
        return True

    def supports_create_or_replace_view(self) -> bool:
        """BigQuery supports CREATE OR REPLACE VIEW."""
        return True

    def supports_if_not_exists_view(self) -> bool:
        """Whether ``CREATE VIEW IF NOT EXISTS`` is supported.

        ``True``: the documented grammar is
        ``CREATE [ OR REPLACE ] VIEW [ IF NOT EXISTS ] view_name ... AS
        query_expression``, and the two header qualifiers are mutually
        exclusive. This replaces the old ``False``, which the reference page
        contradicts.

        Reference (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_view_statement
        """
        return True

    def format_create_view_statement(self, expr: "CreateViewStatement") -> Tuple[str, tuple]:
        """Format ``CREATE VIEW``, refusing the mutually exclusive header pair.

        BigQuery's grammar says ``OR REPLACE`` *cannot appear with*
        ``IF NOT EXISTS``. Core formats each flag independently, so without
        this guard a node carrying both would produce SQL the service rejects.
        The materialized-view path already raises ``ValueError`` for the same
        pair; this makes the regular-view path agree with it.

        Raises:
            ValueError: when both ``replace`` and ``if_not_exists`` are set.
        """
        if expr.replace and expr.if_not_exists:
            raise ValueError(
                "BigQuery rejects OR REPLACE together with IF NOT EXISTS"
            )
        return super().format_create_view_statement(expr)

    def supports_if_exists_view(self) -> bool:
        """Whether ``DROP VIEW IF EXISTS`` is supported.

        ``True``: the documented grammar is
        ``DROP VIEW [ IF EXISTS ] view_name``.

        Declared ahead of core's ``DropViewMixin`` default of ``False``, so the
        answer is this dialect's rather than an inherited fallback.

        Reference (fetched 2026-11-25):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_view_statement
        """
        return True


__all__ = ["BigQueryViewMixin"]
