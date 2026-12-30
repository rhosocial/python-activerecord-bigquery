# src/rhosocial/activerecord/backend/impl/bigquery/expression/statements/row_access_policy.py
"""BigQuery ROW ACCESS POLICY DDL expressions.

GoogleSQL syntax (BigQuery Standard SQL DDL reference)::

    CREATE [ OR REPLACE ] ROW ACCESS POLICY [ IF NOT EXISTS ]
    row_access_policy_name ON table_name
    [ GRANT TO ( grantee_list ) ]
    FILTER USING ( filter_expression );

    DROP ROW ACCESS POLICY [ IF EXISTS ] row_access_policy_name ON table_name;
    DROP ALL ROW ACCESS POLICIES ON table_name;

Notes:
    * ``OR REPLACE`` and ``IF NOT EXISTS`` are mutually exclusive.
    * A policy name is unique per table and follows the same identifier rules
      as other table-scoped objects.
    * ``GRANT TO`` takes a list of grantees (strings such as user/group/service
      account principals) as formatted by the caller; this node accepts the raw
      grantee strings and quotes them as string literals.
    * ``filter_expression`` is formatted verbatim as SQL (a trusted SQL
      fragment supplied by the caller) because it is a boolean expression,
      not a bind parameter.

Evidence (fetched 2026-12-26):
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#create_row_access_policy_statement
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_row_access_policy_statement
https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language#drop_all_row_access_policies_statement
"""
from typing import Any, Optional, Sequence, TYPE_CHECKING

from rhosocial.activerecord.backend.expression.bases.bases import BaseExpression
from rhosocial.activerecord.backend.expression.objects import Table

if TYPE_CHECKING:  # pragma: no cover
    from ...dialect import BigQueryDialect


class BigQueryCreateRowAccessPolicyStatement(BaseExpression):
    """``CREATE [OR REPLACE] ROW ACCESS POLICY [IF NOT EXISTS] ... ON table``."""

    def __init__(
        self,
        dialect: "BigQueryDialect",
        policy_name: str,
        table: Table,
        filter_expression: str,
        *,
        grantees: Optional[Sequence[str]] = None,
        or_replace: bool = False,
        if_not_exists: bool = False,
    ):
        super().__init__(dialect)
        if not isinstance(policy_name, str) or not policy_name.strip():
            raise ValueError("policy_name must be a non-empty string")
        if not isinstance(filter_expression, str) or not filter_expression.strip():
            raise ValueError("filter_expression must be a non-empty SQL string")
        if or_replace and if_not_exists:
            raise ValueError(
                "BigQuery rejects OR REPLACE together with IF NOT EXISTS for row access policies"
            )
        self.policy_name = policy_name
        self.table = table
        self.filter_expression = filter_expression
        self.grantees = list(grantees) if grantees is not None else []
        self.or_replace = or_replace
        self.if_not_exists = if_not_exists

    @property
    def format_method(self) -> str:
        return "format_bigquery_create_row_access_policy_statement"


class BigQueryDropRowAccessPolicyStatement(BaseExpression):
    """``DROP ROW ACCESS POLICY [IF EXISTS] name ON table``."""

    def __init__(
        self,
        dialect: "BigQueryDialect",
        policy_name: str,
        table: Table,
        *,
        if_exists: bool = False,
    ):
        super().__init__(dialect)
        if not isinstance(policy_name, str) or not policy_name.strip():
            raise ValueError("policy_name must be a non-empty string")
        self.policy_name = policy_name
        self.table = table
        self.if_exists = if_exists

    @property
    def format_method(self) -> str:
        return "format_bigquery_drop_row_access_policy_statement"


class BigQueryDropAllRowAccessPoliciesStatement(BaseExpression):
    """``DROP ALL ROW ACCESS POLICIES ON table``."""

    def __init__(
        self,
        dialect: "BigQueryDialect",
        table: Table,
    ):
        super().__init__(dialect)
        self.table = table

    @property
    def format_method(self) -> str:
        return "format_bigquery_drop_all_row_access_policies_statement"


__all__ = [
    "BigQueryCreateRowAccessPolicyStatement",
    "BigQueryDropRowAccessPolicyStatement",
    "BigQueryDropAllRowAccessPoliciesStatement",
]
