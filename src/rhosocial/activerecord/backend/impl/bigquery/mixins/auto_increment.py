# src/rhosocial/activerecord/backend/impl/bigquery/mixins/auto_increment.py
"""BigQuery's auto-increment domain: the parameterless marker, refused.

``AUTO_INCREMENT`` is not part of GoogleSQL. BigQuery's server-generated column
mechanism is the parameterised ``GENERATED ... AS IDENTITY`` clause, a different
node with its own probes (``mixins/identity_column.py``). This switch answers
the parameterless mechanism and declines it explicitly.

It lived in ``capabilities.py`` until the dialect refactor, which resolved it to
``bigquery:capabilities`` -- a catch-all that named no domain.
"""


class BigQueryAutoIncrementMixin:
    """BigQuery's refusal of the bare ``AUTO_INCREMENT`` column marker."""

    #: No group-level gate of its own: the formatter and the gate validator
    #: belong to the shared ``auto_increment_column`` group, whose one check
    #: reads this answer.
    __capability_gate__ = False

    def supports_auto_increment_column(self) -> bool:
        """Whether BigQuery accepts a bare ``AUTO_INCREMENT`` column marker.

        ``False``: ``AUTO_INCREMENT`` is not part of GoogleSQL. BigQuery's
        server-generated column mechanism is the parameterised
        ``GENERATED ... AS IDENTITY`` clause, which is a different node
        (``IdentityClause``) with its own probes; see
        :class:`~...mixins.identity_column.BigQueryIdentityColumnMixin`.

        This replaces the old ``supports_auto_increment()`` probe, which
        answered ``True`` for the standard clause without any formatter ever
        consulting it. The two mechanisms are declared separately, and this
        one is declined explicitly.
        """
        return False


__all__ = ["BigQueryAutoIncrementMixin"]
