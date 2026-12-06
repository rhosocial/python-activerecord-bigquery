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
from .data_adapter_suggestion import BigQueryDataAdapterSuggestionMixin
from .data_type_suggestion import BigQueryDataTypeSuggestionMixin
from .dml_returning_suggestion import BigQueryDMLReturningSuggestionMixin
from .function_suggestion import BigQueryFunctionSuggestionMixin
from .generated_key_suggestion import BigQueryGeneratedKeySuggestionMixin
from .partition_pruning_suggestion import BigQueryPartitionPruningSuggestionMixin
from .partition_suggestions import (
    BigQueryPartitionAddSuggestionMixin,
    BigQueryPartitionBuildSuggestionMixin,
    BigQueryPartitionDropSuggestionMixin,
    BigQueryPartitionMergeSuggestionMixin,
    BigQueryPartitionRetentionSuggestionMixin,
    BigQueryPartitionSplitSuggestionMixin,
    BigQueryPartitionTableAlterSuggestionMixin,
    BigQueryPartitionTableDropSuggestionMixin,
)
from .specific_column_type_suggestion import BigQuerySpecificColumnTypeSuggestionMixin
from .specific_data_adapter_suggestion import BigQuerySpecificDataAdapterSuggestionMixin
from .specific_data_type_suggestion import BigQuerySpecificDataTypeSuggestionMixin
from .substitute_type_suggestion import BigQuerySubstituteTypeSuggestionMixin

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
    "BigQueryColumnReorderSuggestionMixin",
    "BigQueryTableConstraintChangeSuggestionMixin",
    "BigQueryTableIndexChangeSuggestionMixin",
    "BigQueryPartitionSchemeChangeSuggestionMixin",
    "BigQueryPartitionBuildSuggestionMixin",
    "BigQueryPartitionAddSuggestionMixin",
    "BigQueryPartitionDropSuggestionMixin",
    "BigQueryPartitionRetentionSuggestionMixin",
    "BigQueryPartitionTableDropSuggestionMixin",
    "BigQueryPartitionTableAlterSuggestionMixin",
    "BigQueryPartitionSplitSuggestionMixin",
    "BigQueryPartitionMergeSuggestionMixin",
    "BigQueryPartitionPruningSuggestionMixin",
]
