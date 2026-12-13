# src/rhosocial/activerecord/backend/impl/bigquery/mixins/object_identifier.py
"""BigQuery identifier formatting mixin.

The module leaf carries the ``object_`` prefix because what it holds is a *name*
formatter, not a capability domain. ``group_for_provider`` (in the testsuite's
``dialect_diff``) reads the group from the provider's module leaf, so a module
spelled ``identifier.py`` made ``bigquery:identifier`` appear as a capability
group holding one member -- ``format_identifier`` -- which renders a name and
answers no capability question. The ``.mixins.object_`` path marker is what the
kernel recognises: it keeps name and identifier formatters out of the group
surface entirely (``is_capability_domain`` returns False for them), which is
where core keeps its own ``format_identifier`` (on ``SQLDialectBase``, whose
module is excluded as language structure).

The spelling mirrors the generic layer's convention for the same content:
``mixins/object_table_name.py`` and its siblings.
"""


def _escape_backticks(identifier: str) -> str:
    """Double every backtick so the name is one quoted BigQuery identifier.

    Atom escaping is a dedicated primitive, not a rewrite performed by the
    formatter itself: the formatter only quotes the already-escaped atom.
    """
    return identifier.replace("`", "``")


class BigQueryIdentifierMixin:
    """BigQuery identifier formatting using backtick quoting."""

    def format_identifier(self, identifier: str, need_quote: bool = True) -> str:
        """Format a BigQuery identifier using backtick quoting.

        Args:
            identifier: Raw identifier string.
            need_quote: Whether the identifier needs quoting. When False the
                identifier is returned unchanged (with a warning if it is a
                reserved word).
        """
        if not need_quote:
            if self.is_reserved_word(identifier):
                import warnings

                from rhosocial.activerecord.backend.warnings import (
                    IdentifierQuotingWarning,
                )

                warnings.warn(
                    f"Identifier '{identifier}' is a reserved word in {self.name} "
                    f"and may cause SQL errors without quoting.",
                    IdentifierQuotingWarning,
                    stacklevel=2,
                )
            return identifier
        escaped = _escape_backticks(identifier)
        return f"`{escaped}`"


__all__ = ['BigQueryIdentifierMixin']
