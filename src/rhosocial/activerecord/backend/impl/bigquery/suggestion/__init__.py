# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/__init__.py
"""BigQuery backend-suggestion implementations.

Every implementation here sits in the fixed suggestion namespace. One module
per family; the generic table and its backend-owned complement are separate
modules, and the aggregate names the composition layer imports live in the
compatibility modules under ``mixins``.
"""

from .batch_limits_suggestion import BigQueryBatchLimitsSuggestionMixin
from .change_suggestions import (
    BigQueryColumnReorderSuggestionMixin,
    BigQueryPartitionSchemeChangeSuggestionMixin,
    BigQueryTableConstraintChangeSuggestionMixin,
    BigQueryTableIndexChangeSuggestionMixin,
)
from .column_type_suggestion import BigQueryColumnTypeSuggestionMixin
from .create_table_layout_suggestion import BigQueryCreateTableLayoutSuggestionMixin
from .create_table_suggestion import BigQueryCreateTableSuggestionMixin
from .alter_table_suggestion import BigQueryAlterTableSuggestionMixin
from .data_adapter_suggestion import BigQueryDataAdapterSuggestionMixin
from .drop_table_suggestion import BigQueryDropTableSuggestionMixin
from .data_type_suggestion import BigQueryDataTypeSuggestionMixin
from .dml_returning_suggestion import BigQueryDMLReturningSuggestionMixin
from .function_suggestion import BigQueryFunctionSuggestionMixin
from .generated_key_suggestion import BigQueryGeneratedKeySuggestionMixin
from .index_suggestion import BigQueryIndexSuggestionMixin
from .partition_add_suggestion import BigQueryPartitionAddSuggestionMixin
from .partition_build_suggestion import BigQueryPartitionBuildSuggestionMixin
from .partition_drop_suggestion import BigQueryPartitionDropSuggestionMixin
from .partition_merge_suggestion import BigQueryPartitionMergeSuggestionMixin
from .partition_remove_partitioning_suggestion import (
    BigQueryPartitionRemovePartitioningSuggestionMixin,
)
from .partition_retention_suggestion import BigQueryPartitionRetentionSuggestionMixin
from .partition_split_suggestion import BigQueryPartitionSplitSuggestionMixin
from .partition_table_drop_suggestion import BigQueryPartitionTableDropSuggestionMixin
from .specific_column_type_suggestion import BigQuerySpecificColumnTypeSuggestionMixin
from .specific_data_adapter_suggestion import BigQuerySpecificDataAdapterSuggestionMixin
from .specific_data_type_suggestion import BigQuerySpecificDataTypeSuggestionMixin
from .substitute_type_suggestion import BigQuerySubstituteTypeSuggestionMixin
from .table_reshape_suggestion import BigQueryTableReshapeSuggestionMixin
from .upsert_suggestion import BigQueryUpsertSuggestionMixin

__all__ = [
    "BigQueryBatchLimitsSuggestionMixin",
    "BigQueryColumnTypeSuggestionMixin",
    "BigQuerySpecificColumnTypeSuggestionMixin",
    "BigQueryDataTypeSuggestionMixin",
    "BigQuerySpecificDataTypeSuggestionMixin",
    "BigQueryDataAdapterSuggestionMixin",
    "BigQuerySpecificDataAdapterSuggestionMixin",
    "BigQuerySubstituteTypeSuggestionMixin",
    "BigQueryDMLReturningSuggestionMixin",
    "BigQueryCreateTableLayoutSuggestionMixin",
    "BigQueryFunctionSuggestionMixin",
    "BigQueryGeneratedKeySuggestionMixin",
    "BigQueryIndexSuggestionMixin",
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
    "BigQueryUpsertSuggestionMixin",
]
