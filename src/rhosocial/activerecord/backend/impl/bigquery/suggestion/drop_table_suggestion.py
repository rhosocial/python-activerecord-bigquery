# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/drop_table_suggestion.py
"""BigQuery's DROP TABLE suggestion."""

from __future__ import annotations

from ....expression.objects import Table
from ....expression.statements import DropTableStatement
from ....suggestion import (
    DropTableSuggestion,
    PartitionProperty,
    SuggestionAnswerStatus,
    SuggestionValueState,
    partition_property_reports,
)

__all__ = ["BigQueryDropTableSuggestionMixin"]


class BigQueryDropTableSuggestionMixin:
    """Render the supplied table reference as one inline DROP TABLE statement."""

    def suggest_drop_table(self, request) -> DropTableSuggestion:
        table = request.table
        statement = DropTableStatement(self, table) if isinstance(table, Table) else None
        supported = statement is not None and self.supports_drop_table()
        reports = partition_property_reports(
            request.requested,
            (PartitionProperty.TABLE,) if table is not None else (),
            {
                name: (
                    "DROP TABLE needs an expression Table reference"
                    if name is PartitionProperty.TABLE
                    else "the requested DROP TABLE property is unavailable"
                )
                for name in request.requested
            },
        )
        return DropTableSuggestion(
            status=(
                SuggestionAnswerStatus.SATISFIED
                if supported
                else SuggestionAnswerStatus.REFUSED
            ),
            state=SuggestionValueState.VALUED if supported else SuggestionValueState.ABSENT,
            statements=(statement,) if supported else (),
            inline=supported,
            transactional_ddl=getattr(
                self, "supports_transactional_ddl", lambda: False
            )(),
            property_reports=reports,
        )
