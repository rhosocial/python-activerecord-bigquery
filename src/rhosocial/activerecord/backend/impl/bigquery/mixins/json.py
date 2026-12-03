# src/rhosocial/activerecord/backend/impl/bigquery/mixins/json.py
"""BigQuery's JSON domain: whether JSON operations exist and how they render.

Two questions live here. The native ``JSON`` *type* is the data-type domain's
answer (``mixins/data_type.py``); this module owns the *operations* over a
document -- the probe core's JSON layer consults and the two-path formatter
(``JSON_QUERY`` / ``JSON_VALUE``).

Both lived in ``capabilities.py`` until the dialect refactor, which resolved
them to ``bigquery:capabilities`` -- a catch-all that named no domain.
"""
from typing import Any, Tuple


class BigQueryJSONOperationsMixin:
    """BigQuery's JSON query answers and spelling."""

    #: The group is addressed by the capability the probe names
    #: (``supports_json_operations``), not by the module spelling.
    __capability_group__ = "json_operations"
    #: The group's master gate is the probe whose name spells the group.
    __capability_gate__ = True

    #: The JSON path functions BigQuery spells this way. Declared so the
    #: "no foreign syntax" contract can tell a function this dialect has from
    #: one it inherited; the same tuple feeds ``suggest_functions`` (in
    #: ``suggestion/function_suggestion.py``, which reads it off the instance).
    #:
    #: There is no ``supports_json_function(name)`` probe: a support switch is
    #: parameterless, and the formatter below does not need a name lookup.
    _JSON_FUNCTION_NAMES = ("JSON_QUERY", "JSON_VALUE")

    def supports_json_operations(self) -> bool:
        return True

    def validate_json_operations_gate(self, expr: Any) -> bool:
        """One check: document-access JSON operations are expressible."""
        from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

        if not self.supports_json_operations():
            raise UnsupportedFeatureError(self.name, "JSON operations")
        return True

    def supports_json_type(self) -> bool:
        """BigQuery has a JSON type and the functions that read it.

        ``True``. The switch answers the JSON *query* domain, not the type
        family (``supports_json`` in ``data_type.py`` answers that): it is
        core's ``JSONMixin`` question about document access, so it is declared
        here, ahead of core's mixin, rather than on the type-family class.
        """
        return True

    def format_json_function_expression(self, expr) -> Tuple[str, tuple]:
        """Render a JSON path with JSON_QUERY / JSON_VALUE.

        The core default emits JSON_EXTRACT and JSON_UNQUOTE, and BigQuery has
        neither — it spells them JSON_QUERY and JSON_VALUE. `->` asks for a
        document and `->>` for text, which is the same distinction those two
        functions draw.
        """
        self.validate_json_operations_gate(expr)
        from ....expression import bases

        if isinstance(expr.column, bases.BaseExpression):
            col_sql, col_params = expr.column.to_sql()
        else:
            col_sql, col_params = self.format_identifier(str(expr.column)), ()

        path = _jsonpath_literal(self, expr.path)
        if expr.operation == "->>":
            sql = f"JSON_VALUE({col_sql}, {path})"
        else:
            sql = f"JSON_QUERY({col_sql}, {path})"

        if expr.alias:
            sql = f"{sql} AS {self.format_identifier(expr.alias)}"
        return sql, col_params


def _jsonpath_literal(dialect, path: str) -> str:
    """Render a jsonpath as a bound-parameter-free SQL string literal.

    BigQuery's JSON functions take the path as a literal, and the shared form
    already is one: ``$.a.b`` needs no rewriting, only quoting and escaping,
    which format_literal is there to do.
    """
    return dialect.format_literal(str(path or "").strip() or "$")


__all__ = ["BigQueryJSONOperationsMixin"]
