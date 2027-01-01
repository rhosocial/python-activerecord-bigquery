# src/rhosocial/activerecord/backend/impl/bigquery/mixins/dql.py
"""BigQuery's query-shaping domain.

What is left after the dialect refactor split the domains out of this module:
the column reference formatter, the namespace-qualification answer it consults,
and the two ordering probes. The set-operation formatter moved to
``set_operation.py``, the two datetime-difference formatters to ``datetime.py``
and the LIKE predicate to ``predicate.py`` -- each had been resolving to
``bigquery:dql`` while belonging to a domain of its own.
"""
from __future__ import annotations

from typing import Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.column_types import Column


class BigQueryDQLMixin:
    """BigQuery query-shaping answers and the column formatter."""

    def supports_having_without_group_by(self) -> bool:
        """BigQuery allows HAVING without GROUP BY (the whole result is one group)."""
        return True

    #: No group-level master gate: each member probe answers its own question.
    __capability_gate__ = False

    def supports_fetch_with_ties(self) -> bool:
        """BigQuery does not support FETCH ... WITH TIES."""
        return False

    def supports_nulls_first_last(self) -> bool:
        """BigQuery does not support explicit NULLS FIRST/LAST ordering."""
        return False

    def default_nulls_order(self, direction):
        """BigQuery treats NULL as the smallest value (ASC -> FIRST, DESC -> LAST)."""
        from rhosocial.activerecord.backend.expression.query_parts.query_parts import NullsOrder, SortDirection

        direction = SortDirection(direction) if isinstance(direction, str) else direction
        return NullsOrder.LAST if direction == SortDirection.DESC else NullsOrder.FIRST

    def supports_column_namespace_qualification(self) -> bool:
        """BigQuery never prefixes a column with a project or a dataset.

        GoogleSQL has no ``dataset.column`` construct. A column is qualified by
        its relation -- ``table.column``, or the fully qualified
        ``project.dataset.table.column`` path when a query reaches across
        datasets -- and the namespace belongs to the relation named in the
        FROM clause. A namespace on the column alone is therefore not
        something this dialect formats.

        Declared rather than assumed, because the distinction is what makes
        the error in :meth:`format_column` possible: leaving the namespace out
        is correct when a table carries it, and indefensible when nothing does.
        """
        return False

    def format_column(self, expr: Column) -> Tuple[str, tuple]:
        """Format a column reference, which BigQuery qualifies by table only.

        Args:
            expr: The column being formatted.

        Returns:
            Tuple of (SQL string, empty params tuple).

        Raises:
            UnsupportedFeatureError: the column carries a dataset but no table.
                There is then no relation for the namespace to qualify, and the
                only two honest outcomes are to format it or to refuse it.
                Emitting a bare ``column`` would silently read a different
                table than the caller named.
        """
        if expr.schema_name and not self.supports_column_namespace_qualification():
            if not expr.table:
                raise UnsupportedFeatureError(
                    self.name,
                    "schema-qualified column references",
                    suggestion=(
                        f"column {expr.name!r} carries "
                        f"schema_name={expr.schema_name!r} but no table, and "
                        f"{self.name} qualifies a column by its relation only; "
                        f"put the dataset on the FROM relation, or pass "
                        f"table=... as well"
                    ),
                )

        if expr.table:
            col_sql = (
                f"{self.format_identifier(expr.table, expr.table_need_quote)}."
                f"{self.format_identifier(expr.name, expr.name_need_quote)}"
            )
        else:
            col_sql = self.format_identifier(expr.name, expr.name_need_quote)
        if expr.alias:
            col_sql = f"{col_sql} AS {self.format_identifier(expr.alias, expr.alias_need_quote)}"
        return col_sql, ()


__all__ = ["BigQueryDQLMixin"]
