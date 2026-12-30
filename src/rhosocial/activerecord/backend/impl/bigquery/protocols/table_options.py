# src/rhosocial/activerecord/backend/impl/bigquery/protocols/table_options.py
"""BigQuery table-option DDL protocol."""

from typing import Protocol, runtime_checkable, Tuple, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from ..expression.statements.table_options import (
        BigQueryAlterTableSetOptionsStatement,
    )


@runtime_checkable
class BigQueryTableOptionsSupport(Protocol):
    """``ALTER TABLE ... SET OPTIONS``.

    GoogleSQL syntax::

        ALTER TABLE [ IF EXISTS ] table_name SET OPTIONS ( table_set_options_list )

    ``table_name`` is a core ``Table`` object -- dataset in ``schema_name`` and
    project in ``catalog_name`` -- so the statement formats its target through
    the shared qualified-name formatter. There is no ``UNSET OPTIONS`` statement
    in the official reference; clearing is ``SET OPTIONS(option_name = NULL)``.
    """

    def supports_alter_table_options(self) -> bool:
        """Whether ``ALTER TABLE ... SET OPTIONS`` is available."""
        ...

    def format_bigquery_alter_table_set_options_statement(
        self, expr: "BigQueryAlterTableSetOptionsStatement"
    ) -> Tuple[str, tuple]:
        """Format ``ALTER TABLE [IF EXISTS] ... SET OPTIONS(...)``."""
        ...
