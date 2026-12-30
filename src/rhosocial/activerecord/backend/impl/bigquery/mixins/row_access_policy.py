# src/rhosocial/activerecord/backend/impl/bigquery/mixins/row_access_policy.py
"""BigQuery ROW ACCESS POLICY DDL formatters.

Evidence (fetched 2026-12-26):
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_row_access_policy_statement
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_row_access_policy_statement
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_all_row_access_policies_statement
"""
from typing import Any, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression.objects import Table

if TYPE_CHECKING:  # pragma: no cover
    from ..expression.statements.row_access_policy import (
        BigQueryCreateRowAccessPolicyStatement,
        BigQueryDropAllRowAccessPoliciesStatement,
        BigQueryDropRowAccessPolicyStatement,
    )


class BigQueryRowAccessPolicyMixin:
    """Formatters for BigQuery row access policy DDL."""

    #: The group's master gate is the probe whose name spells the group.
    __capability_gate__ = True

    def supports_row_access_policy(self) -> bool:
        """BigQuery has native row access policy statements."""
        return True

    def validate_row_access_policy_gate(self, expr: Any) -> bool:
        """One check: row access policies are expressible. Returns True or raises."""
        if not self.supports_row_access_policy():
            raise UnsupportedFeatureError(self.name, "ROW ACCESS POLICY")
        return True

    def format_bigquery_create_row_access_policy_statement(
        self, expr: "BigQueryCreateRowAccessPolicyStatement"
    ) -> Tuple[str, tuple]:
        self.validate_row_access_policy_gate(expr)
        if not isinstance(expr.table, Table):
            raise TypeError(
                f"BigQueryCreateRowAccessPolicyStatement.table must be a Table, got {type(expr.table).__name__}"
            )
        table_sql, _ = expr.table.to_sql()
        parts = ["CREATE"]
        if expr.or_replace:
            parts.append("OR REPLACE")
        parts.append("ROW ACCESS POLICY")
        if expr.if_not_exists:
            parts.append("IF NOT EXISTS")
        parts.extend([self.format_identifier(expr.policy_name), "ON", table_sql])
        if expr.grantees:
            grantees = ", ".join(f"'{self.escape_sql_string(g)}'" for g in expr.grantees)
            parts.append(f"GRANT TO ({grantees})")
        parts.append(f"FILTER USING ({expr.filter_expression})")
        return " ".join(parts), ()

    def format_bigquery_drop_row_access_policy_statement(
        self, expr: "BigQueryDropRowAccessPolicyStatement"
    ) -> Tuple[str, tuple]:
        self.validate_row_access_policy_gate(expr)
        if not isinstance(expr.table, Table):
            raise TypeError(
                f"BigQueryDropRowAccessPolicyStatement.table must be a Table, got {type(expr.table).__name__}"
            )
        table_sql, _ = expr.table.to_sql()
        parts = ["DROP ROW ACCESS POLICY"]
        if expr.if_exists:
            parts.append("IF EXISTS")
        parts.extend([self.format_identifier(expr.policy_name), "ON", table_sql])
        return " ".join(parts), ()

    def format_bigquery_drop_all_row_access_policies_statement(
        self, expr: "BigQueryDropAllRowAccessPoliciesStatement"
    ) -> Tuple[str, tuple]:
        self.validate_row_access_policy_gate(expr)
        if not isinstance(expr.table, Table):
            raise TypeError(
                f"BigQueryDropAllRowAccessPoliciesStatement.table must be a Table, got {type(expr.table).__name__}"
            )
        table_sql, _ = expr.table.to_sql()
        return f"DROP ALL ROW ACCESS POLICIES ON {table_sql}", ()


__all__ = ["BigQueryRowAccessPolicyMixin"]
