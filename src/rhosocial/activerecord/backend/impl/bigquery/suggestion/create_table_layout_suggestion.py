# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/create_table_layout_suggestion.py
"""BigQuery's CREATE TABLE layout answer: assembled from its own probes."""

from rhosocial.activerecord.backend.suggestion.definitions.create_table_layout import (
    CreateTableLayoutProperty,
    CreateTableLayoutRequest,
    CreateTableLayoutStrategy,
    CreateTableLayoutSuggestion,
)
from rhosocial.activerecord.backend.suggestion.definitions.property import (
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)

__all__ = ["BigQueryCreateTableLayoutSuggestionMixin"]

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_CREATE_TABLE_LAYOUT_REQUEST = CreateTableLayoutRequest()


class BigQueryCreateTableLayoutSuggestionMixin:
    """Report whether index and comment clauses travel inline with CREATE TABLE."""

    def suggest_create_table_layout(
        self, request: CreateTableLayoutRequest = _DEFAULT_CREATE_TABLE_LAYOUT_REQUEST
    ) -> CreateTableLayoutSuggestion:
        # Assembled from the dialect's own probes: BigQuery has no inline index
        # clause (the core default answers False) but does carry a table comment
        # inline via OPTIONS(description=...). Mixed capabilities mean the
        # indexes have to be emitted as separate statements, hence "split".
        inline_index = self.supports_inline_index()
        inline_comment = self.supports_table_comment()
        return CreateTableLayoutSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            strategy=(
                CreateTableLayoutStrategy.SINGLE
                if inline_index and inline_comment
                else CreateTableLayoutStrategy.SPLIT
            ),
            inline_index=inline_index,
            inline_comment=inline_comment,
            property_reports=suggestion_property_reports(
                [property_.value for property_ in request.requested],
                [
                    property_.value
                    for property_, answer in (
                        (CreateTableLayoutProperty.INLINE_INDEX, inline_index),
                        (CreateTableLayoutProperty.INLINE_COMMENT, inline_comment),
                    )
                    if answer
                ],
                {
                    CreateTableLayoutProperty.INLINE_INDEX.value: (
                        "BigQuery has no inline index definition in CREATE TABLE"
                    ),
                    CreateTableLayoutProperty.INLINE_COMMENT.value: (
                        "BigQuery cannot inline a table comment"
                    ),
                },
            ),
        )
