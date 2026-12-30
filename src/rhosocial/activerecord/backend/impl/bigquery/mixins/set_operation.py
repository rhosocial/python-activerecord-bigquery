# src/rhosocial/activerecord/backend/impl/bigquery/mixins/set_operation.py
"""BigQuery's set-operation domain.

One domain, both halves: the four switches say which operations exist, and the
one spelling hook says how the operator is written. The spelling is a *word*
mapping, so it is answered by :meth:`set_operation_keyword` -- the hook both
node shapes call -- rather than by an override of the binary formatter: a
``SetOperation`` and a ``SetOperationStatement`` now write the same qualifier,
and neither can skip the capability probes the core formatters apply.

GoogleSQL's grammar has no bare set operator::

    set_operator:
      UNION { ALL | DISTINCT } | INTERSECT DISTINCT | EXCEPT DISTINCT

so every spelling carries an explicit ``ALL`` or ``DISTINCT``. A bare
SQL-standard ``UNION`` means ``UNION DISTINCT``, and the qualifier is what
tells ``union`` from ``union_all``; without it the reader and the server would
disagree about which one was meant. ``INTERSECT ALL`` / ``EXCEPT ALL`` have no
word at all, so the request cannot be created -- the closed word set is the
refusal.

Operands may be parenthesised (that is the grammar's grouping form, and it is
what keeps a nested set operation from being flattened into a different
associativity), so ``supports_set_operation_parenthesized_arms`` is True.
Result-level ``ORDER BY`` / ``LIMIT`` is left at the conservative default: the
supported route in this layer is to wrap the compound in a ``Subquery``
(``Subquery(dialect, compound, alias=...)``), which carries the clause outside
the compound. A per-arm trailing clause is refused by name rather than
formatted as if it shaped the whole compound.
"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.sources.query_sources import (
        SetOperationKind,
    )

#: The node's operation words mapped to the spelling GoogleSQL needs. Every
#: entry carries the explicit ALL/DISTINCT qualifier the grammar requires.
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

    def supports_set_operation_parenthesized_arms(self) -> bool:
        """Operands may be parenthesised, so a nested compound stays grouped."""
        return True

    def supports_set_operation_for_update(self) -> bool:
        """GoogleSQL has no row-locking clause to place on a compound."""
        return False

    def set_operation_keyword(self, op: "SetOperationKind") -> str:
        """The spelling GoogleSQL writes for *op*, qualifier included.

        Args:
            op: The operation word the node carries.

        Returns:
            BigQuery's spelling of the operator.
        """
        return _OP_SPELLINGS[str(op)]


__all__ = ["BigQuerySetOperationMixin"]
