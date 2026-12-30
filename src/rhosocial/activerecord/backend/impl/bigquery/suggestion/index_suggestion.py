# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/index_suggestion.py
"""BigQuery's index-type suggestion: the index families it actually offers.

BigQuery has no plain ``CREATE INDEX ... USING <method>`` statement, so there
is no access-method catalogue in the classic sense (see
``mixins/index.py``: every plain-index probe answers ``False``). What exists is
a different statement family with its own grammar: ``CREATE SEARCH INDEX`` and
the preview ``CREATE VECTOR INDEX`` / ``CREATE AI INDEX``. The names below are
those families -- normalised, engine-open identifiers -- so a caller asking
"which index kinds does this dialect offer" gets the real answer, while the
``USING_CLAUSE`` property is reported as not honoured: no ``USING`` clause can
be formatted for any of them.
"""

from rhosocial.activerecord.backend.suggestion.definitions.index_type import (
    IndexTypeRequest,
    IndexTypeSuggestion,
)
from rhosocial.activerecord.backend.suggestion.definitions.property import (
    suggestion_property_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)

#: The index families BigQuery's DDL reference documents. ``SEARCH`` is the
#: GA search-index family; ``VECTOR`` is the preview vector-index family.
BIGQUERY_INDEX_TYPES = ("SEARCH", "VECTOR")

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_INDEX_TYPE_REQUEST = IndexTypeRequest()


class BigQueryIndexSuggestionMixin:
    """Answer which index families this dialect offers, and which one a request gets."""

    def suggest_index_types(
        self, request: IndexTypeRequest = _DEFAULT_INDEX_TYPE_REQUEST
    ) -> IndexTypeSuggestion:
        types = BIGQUERY_INDEX_TYPES
        if request.kind is not None:
            wanted = request.kind.upper()
            types = tuple(name for name in types if name == wanted)
        preferred = request.preferred.upper() if request.preferred is not None else None
        using_reason = "BigQuery has no CREATE INDEX ... USING clause"
        if preferred is None:
            honoured = ("types",) if types else ()
            reasons = {"using_clause": using_reason}
            if not types:
                reasons["types"] = f"BigQuery offers no {request.kind} index family"
            return IndexTypeSuggestion(
                SuggestionAnswerStatus.SATISFIED,
                SuggestionValueState.ABSENT,
                types,
                reason="" if types else reasons["types"],
                property_reports=suggestion_property_reports(
                    [property_.value for property_ in request.requested],
                    honoured,
                    reasons,
                ),
            )
        if preferred in types:
            return IndexTypeSuggestion(
                SuggestionAnswerStatus.SATISFIED,
                SuggestionValueState.VALUED,
                types,
                type=preferred,
                property_reports=suggestion_property_reports(
                    [property_.value for property_ in request.requested],
                    ("types",),
                    {"using_clause": using_reason},
                ),
            )
        reason = f"BigQuery has no {preferred} index family; it offers " f"{list(types)!r}"
        reports = suggestion_property_reports(
            [property_.value for property_ in request.requested],
            (),
            {"types": reason, "using_clause": using_reason},
        )
        if request.strict and types:
            return IndexTypeSuggestion(
                SuggestionAnswerStatus.REFUSED,
                SuggestionValueState.ABSENT,
                types,
                alternatives=types,
                reason=reason,
                property_reports=reports,
            )
        return IndexTypeSuggestion(
            SuggestionAnswerStatus.SATISFIED,
            SuggestionValueState.ABSENT,
            types,
            reason=reason + "; the dialect keeps its catalogue",
            property_reports=reports,
        )


__all__ = ["BIGQUERY_INDEX_TYPES", "BigQueryIndexSuggestionMixin"]
