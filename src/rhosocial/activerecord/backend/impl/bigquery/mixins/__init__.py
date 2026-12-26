# src/rhosocial/activerecord/backend/impl/bigquery/mixins/__init__.py
"""BigQuery dialect-specific mixin implementations.

One module per capability domain, and the module leaf is the name the group
resolver reads: ``mixins/ddl_table.py`` answers ``bigquery:ddl_table``,
``mixins/cte.py`` answers ``bigquery:cte``. Nothing capability-shaped lives on
this package's ``__init__`` (its leaf is ``mixins``, which names no domain) and
nothing capability-shaped lives on ``BigQueryDialect`` itself (its module is the
composition skeleton). Re-exports here are for importing callers only; the
providers are the domain modules.
"""

from .advanced_grouping import BigQueryAdvancedGroupingMixin
from .auto_increment import BigQueryAutoIncrementMixin
from .column_type import BigQueryColumnTypeMixin
from .constraint import BigQueryConstraintMixin
from .cte import BigQueryCTEMixin
from .data_type import (
    BigQueryArrayMixin,
    BigQueryGeographyMixin,
    BigQueryJSONMixin,
    BigQueryStructMixin,
    BigQueryTypeSupportMixin,
)
from .data_type_suggestions import BigQueryDataTypeSuggestionsMixin
from .datetime import BigQueryDateTimeMixin
from .ddl_column import BigQueryDDLColumnMixin
from .ddl_table import BigQueryTableMixin
from .ddl_view import BigQueryViewMixin
from .dql import BigQueryDQLMixin
from .explain import BigQueryExplainMixin
from .generated_column import BigQueryGeneratedColumnMixin
from .identity_column import BigQueryIdentityColumnMixin
from .index import BigQueryIndexMixin
from .introspection import BigQueryIntrospectionMixin
from .json import BigQueryJSONOperationsMixin
from .literal import BigQueryLiteralValueMixin
from .materialized_view import BigQueryMaterializedViewMixin
from .row_access_policy import BigQueryRowAccessPolicyMixin
from .search_index import BigQuerySearchIndexMixin
from .snapshot import BigQuerySnapshotTableMixin
from .merge import BigQueryMergeMixin
from .namespace import BigQueryNamespaceMixin
from .object_identifier import BigQueryIdentifierMixin
from .partition import BigQueryPartitionMixin
from .predicate import BigQueryPredicateMixin
from .qualify_clause import BigQueryQualifyClauseMixin
from .schema import BigQuerySchemaMixin
from .set_operation import BigQuerySetOperationMixin
from .table_options import BigQueryTableOptionsMixin
from .transaction import BigQueryTransactionMixin
from .trim import BigQueryTrimMixin
# Suggestion implementations live in the fixed suggestion namespace; the
# classes are re-exported here so ``dialect.py`` keeps one import block.
from ..suggestion import (
    BigQueryBatchLimitsSuggestionMixin,
    BigQueryColumnReorderSuggestionMixin,
    BigQueryCreateTableLayoutSuggestionMixin,
    BigQueryCreateTableSuggestionMixin,
    BigQueryDropTableSuggestionMixin,
    BigQueryAlterTableSuggestionMixin,
    BigQueryFunctionSuggestionMixin,
    BigQueryPartitionAddSuggestionMixin,
    BigQueryPartitionBuildSuggestionMixin,
    BigQueryPartitionDropSuggestionMixin,
    BigQueryPartitionMergeSuggestionMixin,
    BigQueryPartitionRemovePartitioningSuggestionMixin,
    BigQueryPartitionRetentionSuggestionMixin,
    BigQueryPartitionSchemeChangeSuggestionMixin,
    BigQueryPartitionSplitSuggestionMixin,
    BigQueryPartitionTableDropSuggestionMixin,
    BigQueryTableConstraintChangeSuggestionMixin,
    BigQueryTableIndexChangeSuggestionMixin,
    BigQueryTableReshapeSuggestionMixin,
)
from .truncate import BigQueryTruncateMixin
from .upsert import BigQueryUpsertMixin
from .window import BigQueryWindowMixin

__all__ = [
    "BigQueryTypeSupportMixin",
    "BigQueryBatchLimitsSuggestionMixin",
    "BigQueryNamespaceMixin",
    "BigQueryPartitionMixin",
    "BigQueryDQLMixin",
    "BigQuerySchemaMixin",
    "BigQueryDDLColumnMixin",
    "BigQueryConstraintMixin",
    "BigQueryColumnTypeMixin",
    "BigQueryDataTypeSuggestionsMixin",
    "BigQueryCreateTableLayoutSuggestionMixin",
    "BigQueryFunctionSuggestionMixin",
    "BigQueryColumnReorderSuggestionMixin",
    "BigQueryTableConstraintChangeSuggestionMixin",
    "BigQueryTableIndexChangeSuggestionMixin",
    "BigQueryPartitionSchemeChangeSuggestionMixin",
    "BigQueryPartitionBuildSuggestionMixin",
    "BigQueryPartitionAddSuggestionMixin",
    "BigQueryPartitionDropSuggestionMixin",
    "BigQueryPartitionRetentionSuggestionMixin",
    "BigQueryPartitionTableDropSuggestionMixin",
    "BigQueryPartitionRemovePartitioningSuggestionMixin",
    "BigQueryPartitionSplitSuggestionMixin",
    "BigQueryPartitionMergeSuggestionMixin",
    "BigQueryCreateTableSuggestionMixin",
    "BigQueryDropTableSuggestionMixin",
    "BigQueryAlterTableSuggestionMixin",
    "BigQueryTableReshapeSuggestionMixin",
    "BigQueryIdentityColumnMixin",
    "BigQueryIdentifierMixin",
    "BigQueryIndexMixin",
    "BigQueryMaterializedViewMixin",
    "BigQueryRowAccessPolicyMixin",
    "BigQuerySearchIndexMixin",
    "BigQuerySnapshotTableMixin",
    "BigQueryTableOptionsMixin",
    "BigQueryTransactionMixin",
    "BigQueryTrimMixin",
    "BigQueryLiteralValueMixin",
    "BigQueryIntrospectionMixin",
    "BigQueryStructMixin",
    "BigQueryArrayMixin",
    "BigQueryJSONMixin",
    "BigQueryGeographyMixin",
    # One name per domain module added by the dialect refactor.
    "BigQueryAdvancedGroupingMixin",
    "BigQueryAutoIncrementMixin",
    "BigQueryCTEMixin",
    "BigQueryDateTimeMixin",
    "BigQueryExplainMixin",
    "BigQueryGeneratedColumnMixin",
    "BigQueryJSONOperationsMixin",
    "BigQueryMergeMixin",
    "BigQueryPredicateMixin",
    "BigQueryQualifyClauseMixin",
    "BigQuerySetOperationMixin",
    "BigQueryTableMixin",
    "BigQueryTruncateMixin",
    "BigQueryUpsertMixin",
    "BigQueryViewMixin",
    "BigQueryWindowMixin",
]
