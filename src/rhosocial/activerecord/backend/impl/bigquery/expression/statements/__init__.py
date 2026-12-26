# src/rhosocial/activerecord/backend/impl/bigquery/expression/statements/__init__.py
"""Expression namespace: statements.

Every public name from the modules in this namespace is re-exported so
callers can keep importing it from this package. Each name and its defining
module are declared below; the module is imported only when that name is first
asked for.
"""

import importlib

_EXPORTS = {
    "BigQueryAlterMaterializedViewSetOptionsStatement": "materialized_view",
    "BigQueryAlterTableSetOptionsStatement": "table_options",
    "BigQueryCreateMaterializedViewReplicaStatement": "materialized_view",
    "BigQueryCreateMaterializedViewStatement": "materialized_view",
    "BigQueryCreateSearchIndexStatement": "search_index",
    "BigQueryCreateTableStatement": "partition",
    "BigQueryCreateRowAccessPolicyStatement": "row_access_policy",
    "BigQueryCreateSnapshotTableStatement": "snapshot",
    "BigQueryDropAllRowAccessPoliciesStatement": "row_access_policy",
    "BigQueryDropMaterializedViewStatement": "materialized_view",
    "BigQueryDropRowAccessPolicyStatement": "row_access_policy",
    "BigQueryDropSearchIndexStatement": "search_index",
    "BigQuerySearchIndexColumn": "search_index",
}
__all__ = tuple(_EXPORTS)


def __getattr__(name):
    """Resolve a public name from this namespace lazily (no import cycles)."""
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return vars(importlib.import_module(f".{module_name}", __name__))[name]
