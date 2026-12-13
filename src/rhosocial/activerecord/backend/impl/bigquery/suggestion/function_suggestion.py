# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/function_suggestion.py
"""BigQuery's function catalogue and concatenation answers."""

from rhosocial.activerecord.backend.suggestion.definitions import (
    ConcatenationFunctionSuggestion,
    FunctionSuggestion,
)

__all__ = ["BigQueryFunctionSuggestionMixin"]


class BigQueryFunctionSuggestionMixin:
    """BigQuery's function catalogue and concatenation answers."""

    #: BigQuery does not accept ``||`` as concatenation at all; the function is
    #: the only spelling.
    STRING_CONCATENATION = "CONCAT"

    def suggest_concatenation_function(self) -> ConcatenationFunctionSuggestion:
        """BigQuery spells concatenation as ``CONCAT(a, b)``; it has no ``||``."""
        return ConcatenationFunctionSuggestion(function=self.STRING_CONCATENATION)

    def suggest_functions(self) -> FunctionSuggestion:
        """Return the SQL function catalogue this dialect renders.

        BigQuery has no functions module of its own: it renders with the core
        factories and spells them its own way. So the honest answer is the core
        set, less the ones BigQuery spells differently and plus the JSON
        functions declared on ``mixins/json.py`` (read off the instance, so the
        two modules stay independent).

        The method existed only as a Protocol, so calling it returned None and
        a test asking whether a function was supported raised AttributeError on
        the result rather than skipping the test. An empty mapping would be a
        lie in the other direction -- it would skip tests BigQuery passes.
        """
        from ....expression.functions import __all__ as core_functions

        #: Core factories that exist but that BigQuery has no formatter for.
        #: Checked against the core list so a name that is not there does not
        #: masquerade as a decision: naming a function that does not exist
        #: reads as coverage while changing nothing.
        not_available = {
            "json_extract",   # MySQL/MariaDB spelling; BigQuery uses JSON_QUERY
            "xmltable",      # BigQuery has no XMLTABLE
        }
        supported = {name for name in core_functions if name not in not_available}
        supported.update(name.lower() for name in self._JSON_FUNCTION_NAMES)
        return FunctionSuggestion(frozenset(supported))
