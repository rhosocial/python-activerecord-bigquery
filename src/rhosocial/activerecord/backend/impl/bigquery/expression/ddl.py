# src/rhosocial/activerecord/backend/impl/bigquery/expression/ddl.py
"""BigQuery migration-facing DDL surface.

Re-exports base DDL statements/actions and BigQuery-specific DDL statements.
Import migration DDL from this module so migrations stay bound to the BigQuery
backend's own expression namespace.

BigQuery DDL differs from transactional SQL backends (dataset-scoped objects,
partitioning/clustering options, limited ALTER support, no traditional indexes
or constraints). Use only statements supported by the BigQuery dialect.
"""

from rhosocial.activerecord.backend.expression.statements.ddl_table import (
    CreateTableStatement,
    DropTableStatement,
    CreateTableLikeStatement,
    CreateTableCloneStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_alter import (
    AlterTableStatement,
    AlterTableAction,
    AlterTableActionType,
    AddColumnAction,
    DropColumnAction,
    AlterColumnAction,
    RenameColumnAction,
    RenameTableAction,
    ColumnAlterOperation,
)
from rhosocial.activerecord.backend.expression.statements.ddl_view import (
    CreateViewStatement,
    DropViewStatement,
    CreateMaterializedViewStatement,
    DropMaterializedViewStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_schema import (
    CreateSchemaStatement,
    DropSchemaStatement,
)
from rhosocial.activerecord.backend.expression.statements.ddl_truncate import (
    TruncateStatement,
)

from .statements.partition import BigQueryCreateTableStatement
from .statements.table_options import BigQueryAlterTableSetOptionsStatement
from .statements.materialized_view import (
    BigQueryCreateMaterializedViewStatement,
    BigQueryDropMaterializedViewStatement,
    BigQueryAlterMaterializedViewSetOptionsStatement,
    BigQueryCreateMaterializedViewReplicaStatement,
)
from .statements.search_index import (
    BigQueryCreateSearchIndexStatement,
    BigQueryDropSearchIndexStatement,
    BigQuerySearchIndexColumn,
)
from .statements.row_access_policy import (
    BigQueryCreateRowAccessPolicyStatement,
    BigQueryDropRowAccessPolicyStatement,
    BigQueryDropAllRowAccessPoliciesStatement,
)
from .statements.snapshot import BigQueryCreateSnapshotTableStatement
from .query_parts.partition import BigQueryTablePartitionByClause

__all__ = [
    "CreateTableStatement",
    "DropTableStatement",
    "CreateTableLikeStatement",
    "CreateTableCloneStatement",
    "TruncateStatement",
    "AlterTableStatement",
    "AlterTableAction",
    "AlterTableActionType",
    "AddColumnAction",
    "DropColumnAction",
    "AlterColumnAction",
    "RenameColumnAction",
    "RenameTableAction",
    "ColumnAlterOperation",
    "CreateViewStatement",
    "DropViewStatement",
    "CreateMaterializedViewStatement",
    "DropMaterializedViewStatement",
    "CreateSchemaStatement",
    "DropSchemaStatement",
    "BigQueryCreateTableStatement",
    "BigQueryAlterTableSetOptionsStatement",
    "BigQueryCreateMaterializedViewStatement",
    "BigQueryDropMaterializedViewStatement",
    "BigQueryAlterMaterializedViewSetOptionsStatement",
    "BigQueryCreateMaterializedViewReplicaStatement",
    "BigQueryCreateSearchIndexStatement",
    "BigQueryDropSearchIndexStatement",
    "BigQuerySearchIndexColumn",
    "BigQueryCreateRowAccessPolicyStatement",
    "BigQueryDropRowAccessPolicyStatement",
    "BigQueryDropAllRowAccessPoliciesStatement",
    "BigQueryCreateSnapshotTableStatement",
    "BigQueryTablePartitionByClause",
]
