# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/function_suggestion.py
"""BigQuery's function catalogue and concatenation answers.

Both answers are one decision each:

* :meth:`suggest_functions` publishes the set of function names this dialect
  renders, and explains every name a request asks about;
* :meth:`suggest_string_concatenation` answers how text operands are joined.
  BigQuery does not accept ``||`` as concatenation at all, so ``CONCAT`` is the
  only mechanism and a caller asking for the operator is refused (strict) or
  told the default stands.
"""

from rhosocial.activerecord.backend.suggestion.definitions.functions import (
    FunctionEntry,
    FunctionRequest,
    FunctionSuggestion,
    function_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)
from rhosocial.activerecord.backend.suggestion.definitions.string_concatenation import (
    StringConcatenationRequest,
    StringConcatenationSuggestion,
    concatenation_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    type_property_reports,
)

__all__ = ["BigQueryFunctionSuggestionMixin"]

#: One immutable default per family: the requests are frozen, so sharing them
#: as parameter defaults is safe and the signatures stay free of a call.
_DEFAULT_FUNCTION_REQUEST = FunctionRequest()
_DEFAULT_STRING_CONCATENATION_REQUEST = StringConcatenationRequest()

#: Core function factories BigQuery has no formatter for, with the reason a
#: caller reading the entry learns.
_UNAVAILABLE_FUNCTIONS = {
    "json_extract": (
        "BigQuery spells JSON extraction as JSON_QUERY / JSON_VALUE, not "
        "JSON_EXTRACT"
    ),
    "xmltable": "BigQuery has no XMLTABLE function",
}


class BigQueryFunctionSuggestionMixin:
    """BigQuery's function catalogue and concatenation answers."""

    #: BigQuery does not accept ``||`` as concatenation at all; the function is
    #: the only spelling.
    STRING_CONCATENATION = "CONCAT"

    def suggest_string_concatenation(
        self, request: StringConcatenationRequest = _DEFAULT_STRING_CONCATENATION_REQUEST
    ) -> StringConcatenationSuggestion:
        """BigQuery spells concatenation as ``CONCAT(a, b)``; it has no ``||``."""
        return concatenation_answer(self.STRING_CONCATENATION, request, "BigQuery")

    def suggest_functions(
        self, request: FunctionRequest = _DEFAULT_FUNCTION_REQUEST
    ) -> FunctionSuggestion:
        """Return the SQL function catalogue this dialect renders.

        BigQuery has no functions module of its own: it renders with the core
        factories and spells them its own way. So the honest answer is the core
        set, less the ones BigQuery spells differently and plus the JSON
        functions declared on ``mixins/json.py`` (read off the instance, so the
        two modules stay independent).

        ``entries`` answers only the names the request named, so a name kept
        out of the set (a different spelling, a missing function) carries its
        reason instead of silently disappearing.
        """
        from ....expression.functions import __all__ as core_functions

        #: Core factories that exist but that BigQuery has no formatter for.
        #: Checked against the core list so a name that is not there does not
        #: masquerade as a decision: naming a function that does not exist
        #: reads as coverage while changing nothing.
        not_available = set(_UNAVAILABLE_FUNCTIONS)
        supported = {name for name in core_functions if name not in not_available}
        supported.update(name.lower() for name in self._JSON_FUNCTION_NAMES)

        entries = {}
        for name in request.functions:
            if name in supported:
                entries[name] = FunctionEntry(
                    SuggestionAnswerStatus.SATISFIED,
                    SuggestionValueState.VALUED,
                )
            else:
                entries[name] = FunctionEntry(
                    SuggestionAnswerStatus.SATISFIED,
                    SuggestionValueState.ABSENT,
                    reason=_UNAVAILABLE_FUNCTIONS.get(
                        name, "not rendered by this dialect"
                    ),
                )
        reports = type_property_reports(
            request.requested,
            tuple(
                item for item in request.requested if item.value == "catalogue"
            ),
            {
                "version_window": (
                    "BigQuery does not gate its function catalogue by server version"
                ),
            },
        )
        return function_answer(supported, entries, request, reports)
