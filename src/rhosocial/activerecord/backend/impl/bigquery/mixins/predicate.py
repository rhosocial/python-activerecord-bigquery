# src/rhosocial/activerecord/backend/impl/bigquery/mixins/predicate.py
"""BigQuery's predicate domain.

One formatter: ``LIKE`` / ``NOT LIKE`` are BigQuery's, ``ILIKE`` is not, and the
refusal is the domain's answer. It lived in ``dql.py`` until the dialect
refactor, where it resolved to ``bigquery:dql`` -- a query module holding a
predicate domain's member.
"""
from typing import Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:
    from rhosocial.activerecord.backend.expression.predicates import LikePredicate


class BigQueryPredicateMixin:
    """BigQuery's LIKE spelling and ILIKE refusal."""

    #: A container: the LIKE formatter answers no capability question of its own;
    #: the ILIKE answer is its own separate group.
    __capability_kind__ = "container"

    def format_like_predicate(self, expr: "LikePredicate") -> Tuple[str, tuple]:
        """Format a ``LIKE`` predicate, refusing the ``ILIKE`` spelling.

        ``LikePredicate`` carries the operation as a wire word, and the SQL
        keyword is written here. Two of the three words are BigQuery's:
        ``LIKE`` and ``NOT LIKE``. The third is not -- GoogleSQL has no
        ``ILIKE`` operator, and the portable case-insensitive answer is a
        ``LOWER()`` comparison -- so formatting it would hand the server a
        keyword it rejects, from a node the caller created, with nothing on the
        way saying so (a spelling the engine lacks is refused, not silently
        written).

        ``ILikePredicate`` stays a separate promise and a separate kind; it is
        refused by its own absent formatter, not by this method.

        Args:
            expr: The pattern expression exposing ``left``, ``op`` and
                ``pattern``.

        Returns:
            Tuple of (SQL string, parameters tuple).

        Raises:
            UnsupportedFeatureError: ``expr.op`` is ``ILIKE``.
        """
        from rhosocial.activerecord.backend.expression.predicates import LikeOperator

        if expr.op is LikeOperator.ILIKE:
            raise UnsupportedFeatureError(
                self.name,
                "ILIKE",
                "BigQuery has no ILIKE operator; compare LOWER(column) with "
                "LOWER(pattern), or build an ILikePredicate for the portable "
                "form.",
            )
        left_sql, left_params = expr.left.to_sql()
        pattern_sql, pattern_params = expr.pattern.to_sql()
        return (f"{left_sql} {expr.op.keyword} {pattern_sql}", left_params + pattern_params)


__all__ = ["BigQueryPredicateMixin"]
