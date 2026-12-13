# src/rhosocial/activerecord/backend/impl/bigquery/mixins/set_operation.py
"""BigQuery's set-operation domain.

One domain, both halves: the four switches say which operations exist, and the
formatter writes each one with the qualifier GoogleSQL requires. The formatter
lived in ``dql.py`` until the dialect refactor, where it resolved to
``bigquery:dql``; the four switches lived in ``capabilities.py``, a catch-all
that named no domain.
"""
from typing import Tuple

from rhosocial.activerecord.backend.expression.sources import SetOperation

#: The node's operation words mapped to the spelling GoogleSQL needs. Every
#: entry carries the explicit ALL/DISTINCT qualifier the grammar requires --
#: see the method docstring for why none of them can drop it.
_OP_SPELLINGS = {
    "union": "UNION DISTINCT",
    "union_all": "UNION ALL",
    "intersect": "INTERSECT DISTINCT",
    "except": "EXCEPT DISTINCT",
}


class BigQuerySetOperationMixin:
    """BigQuery's set-operation answers and spelling."""

    #: No group-level master gate: the four operators answer separate
    #: questions, and the formatter maps whichever one the node names.
    __capability_gate__ = False

    def supports_union(self) -> bool:
        return True

    def supports_union_all(self) -> bool:
        return True

    def supports_intersect(self) -> bool:
        return True

    def supports_except(self) -> bool:
        return True

    def format_set_operation(self, expr: SetOperation) -> Tuple[str, tuple]:
        """Format a set operation with GoogleSQL's required qualifier.

        BigQuery's grammar has no bare set operator::

            set_operator:
              UNION { ALL | DISTINCT } | INTERSECT DISTINCT | EXCEPT DISTINCT

        The node names the operation with a **word** (``union`` / ``union_all``
        / ``intersect`` / ``except``) and this method maps each word to the
        spelling this backend writes. Every spelling carries an explicit
        ``ALL`` or ``DISTINCT``, because the grammar has no bare form: a bare
        SQL-standard ``UNION`` means ``UNION DISTINCT`` (the Redshift-to-BigQuery
        migration guide rewrites it that way), and emitting the bare operator
        would be invalid SQL.

        That the qualifier is mandatory is now *structural* rather than a
        refusal this formatter has to raise: the word set has no member that
        asks for an unspelled operator, so "neither set nor a qualifier is
        requested" cannot be written at all. ``union`` and ``union_all`` are
        told apart by the modifier alone.

        The grammar has no ``INTERSECT ALL`` / ``EXCEPT ALL``. That too is now
        structural: there is no ``intersect_all`` / ``except_all`` word, so the
        request cannot be spelled and there is nothing left to refuse by name.

        Args:
            expr: The node exposing ``op`` (a word form), ``left`` and
                ``right``.

        Returns:
            Tuple of (SQL string, parameters tuple), carrying the operands'
            parameters in order.
        """
        def _render(node) -> Tuple[str, list]:
            sql, params = node.to_sql()
            if isinstance(node, SetOperation):
                sql = f"({sql})"
            return sql, list(params)

        left_sql, left_params = _render(expr.left)
        right_sql, right_params = _render(expr.right)
        base_sql = f"{left_sql} {_OP_SPELLINGS[expr.op]} {right_sql}"
        return base_sql, tuple(left_params + right_params)


__all__ = ["BigQuerySetOperationMixin"]
