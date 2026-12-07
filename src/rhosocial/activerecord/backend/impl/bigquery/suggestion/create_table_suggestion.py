# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/create_table_suggestion.py
"""BigQuery's CREATE TABLE declaration suggestion."""

from __future__ import annotations

from ....expression.objects import Table
from ....suggestion import (
    CreateTableSuggestion,
    PartitionProperty,
    SuggestionAnswerStatus,
    SuggestionValueState,
    partition_property_reports,
)

__all__ = ["BigQueryCreateTableSuggestionMixin"]


class BigQueryCreateTableSuggestionMixin:
    """Absorb a table declaration into BigQuery's inline CREATE TABLE."""

    def suggest_create_table(self, request) -> CreateTableSuggestion:
        table = request.table
        supported = isinstance(table, Table) and self.supports_create_table()
        reports = partition_property_reports(
            request.requested,
            (PartitionProperty.TABLE,) if isinstance(table, Table) else (),
            {
                name: "CREATE TABLE needs an expression Table reference"
                for name in request.requested
            },
        )
        return CreateTableSuggestion(
            status=(
                SuggestionAnswerStatus.SATISFIED
                if supported
                else SuggestionAnswerStatus.REFUSED
            ),
            state=SuggestionValueState.ABSORBED if supported else SuggestionValueState.ABSENT,
            inline=supported,
            transactional_ddl=getattr(
                self, "supports_transactional_ddl", lambda: False
            )(),
            property_reports=reports,
        )
