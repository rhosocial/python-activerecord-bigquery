# src/rhosocial/activerecord/backend/impl/bigquery/mixins/cte.py
"""BigQuery's common-table-expression domain.

The group is the domain, not a statement: the four switches answer four
questions about ``WITH`` in GoogleSQL (it exists, it nests, it recurses, and
whether the ``AS MATERIALIZED`` hint exists), and the formatter keeps the names
a ``WITH`` binds out of the dataset namespace. The switches lived in
``capabilities.py`` until the dialect refactor, which resolved them to
``bigquery:capabilities`` -- a catch-all that named no domain; the formatter
lived in ``namespace.py``, where it resolved to ``bigquery:namespace``.
"""
from typing import Any, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.statements import WithStatement


class BigQueryCTEMixin:
    """BigQuery's ``WITH`` clause answers."""

    #: The group's master gate is the probe whose name spells the group.
    __capability_gate__ = True

    def supports_cte(self) -> bool:
        return True

    def validate_cte_gate(self, expr: Any) -> bool:
        """One check: ``WITH`` is expressible. Returns True or raises."""
        if not self.supports_cte():
            raise UnsupportedFeatureError(self.name, "WITH clause")
        return True

    def supports_basic_cte(self) -> bool:
        return True

    def supports_recursive_cte(self) -> bool:
        return True

    def supports_materialized_cte(self) -> bool:
        """Whether the ``AS MATERIALIZED`` / ``AS NOT MATERIALIZED`` CTE hint exists.

        ``False``: the documented grammar is
        ``WITH [RECURSIVE] { non_recursive_cte | recursive_cte }[, ...]`` and
        neither hint string occurs on the query-syntax page; GoogleSQL decides
        materialization itself (recursive CTEs are materialized, non-recursive
        ones are not).

        Declared here because core's ``format_cte_clause`` now consults the
        probe when a hint is requested, so the refusal is this dialect's
        documented answer rather than an inherited default.

        Reference (fetched 2026-10-08):
        https://cloud.google.com/bigquery/docs/reference/standard-sql/query-syntax#with_clause
        """
        return False

    def format_with_statement(self, expr: "WithStatement") -> Tuple[str, tuple]:
        """Format ``WITH`` and keep the names it binds unqualified.

        A CTE name is not a dataset relation: qualifying it makes BigQuery look
        for a table of that name.  Measured on the emulator: a query formatted
        as ``FROM test_cli.cli_users`` answers "Table not found" even though
        ``cli_users`` is defined two clauses earlier.  The bound names are
        stacked for the duration of the format, so a nested ``WITH`` only
        hides what it binds itself.

        This is CTE grammar, not naming: it lived in ``namespace.py`` until the
        dialect refactor, where it resolved to ``bigquery:namespace`` even
        though the domain answering it is the ``WITH`` clause. The scope stack
        it maintains is read by the namespace module's
        ``format_qualified_name`` through ``self._cte_scopes``.

        Args:
            expr: The ``WithStatement`` being formatted.

        Returns:
            A ``(sql, params)`` tuple for the full statement.
        """
        self.validate_cte_gate(expr)
        names = {cte.name for cte in expr.ctes}
        if not names:
            return super().format_with_statement(expr)
        scopes = self._cte_scopes()
        scopes.append(names)
        try:
            return super().format_with_statement(expr)
        finally:
            scopes.pop()

    def _cte_scopes(self) -> list:
        """The CTE names visible at this point of the format."""
        try:
            scopes = self._cte_name_scopes
        except AttributeError:
            scopes = self._cte_name_scopes = []
        return scopes


__all__ = ["BigQueryCTEMixin"]
