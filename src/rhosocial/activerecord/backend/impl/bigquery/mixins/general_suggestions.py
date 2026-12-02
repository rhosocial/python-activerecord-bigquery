# src/rhosocial/activerecord/backend/impl/bigquery/mixins/general_suggestions.py
"""BigQuery's non-type production suggestions.

The capability *answers* live on their domain modules; this module holds only
the hooks that answer a suggestion question and therefore name no capability
group. They were on ``capabilities.py`` until the dialect refactor -- a module
whose name promised a domain the whole package actually owned, and whose
``supports_*`` members resolved to ``bigquery:capabilities`` instead of their
own domains.
"""
from rhosocial.activerecord.backend.suggestion.definitions import (
    ConcatenationFunctionSuggestion,
    CreateTableLayoutSuggestion,
    FunctionSuggestion,
)


class BigQueryCreateTableLayoutSuggestionMixin:
    def suggest_create_table_layout(self) -> CreateTableLayoutSuggestion:
        # Assembled from the dialect's own probes: BigQuery has no inline index
        # clause (the core default answers False) but does carry a table comment
        # inline via OPTIONS(description=...).  Mixed capabilities mean the
        # indexes have to be emitted as separate statements, hence "split".
        inline_index = self.supports_inline_index()
        inline_comment = self.supports_table_comment()
        return CreateTableLayoutSuggestion(
            strategy="single" if inline_index and inline_comment else "split",
            inline_index=inline_index,
            inline_comment=inline_comment,
            state="actions",
        )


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
        lie in the other direction — it would skip tests BigQuery passes.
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
        result = {name: name not in not_available for name in core_functions}
        for name in self._JSON_FUNCTION_NAMES:
            result[name.lower()] = True
        return FunctionSuggestion(result)


__all__ = [
    "BigQueryCreateTableLayoutSuggestionMixin",
    "BigQueryFunctionSuggestionMixin",
]
