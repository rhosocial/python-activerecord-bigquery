# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_bigquery_kind_identity.py
"""Kind, class name and formatting entry are three spellings of one identity.

§3 derives the kind from the class name and names the formatting entry
``format_`` + kind. Nothing in the framework compares the three, so nothing
detects a node whose entry is called something else -- and the reader of an
artifact has to know which entry a kind dispatches to, which is exactly the
answer that goes missing.

These cases pin all three sources for every node this backend defines, and the
arrangement that lets a backend entry win: an override placed after the class
it overrides never wins the lookup (§11.1), so each one must resolve ahead of
the core entry of the same name.

Everything here is construction and reflection on the class tree: no
connection, no dialect capability probe, so the file satisfies §12.
"""

import importlib
import pkgutil

import pytest
from rhosocial.activerecord.backend.expression.bases.bases import BaseExpression

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

BIGQUERY_EXPR_PKG = "rhosocial.activerecord.backend.impl.bigquery.expression"


def _bigquery_nodes():
    """Every concrete expression class this backend's package defines."""
    pkg = importlib.import_module(BIGQUERY_EXPR_PKG)
    found = {}
    for module_info in pkgutil.walk_packages(
        pkg.__path__, pkg.__name__ + ".", onerror=lambda _error: None
    ):
        module = importlib.import_module(module_info.name)
        for name, obj in vars(module).items():
            if (
                isinstance(obj, type)
                and obj.__module__ == module_info.name
                and issubclass(obj, BaseExpression)
                and obj is not BaseExpression
                and not getattr(obj, "__abstractmethods__", None)
            ):
                found[f"{module_info.name}.{name}"] = obj
    return found


NODES = _bigquery_nodes()


def _declared_entry(cls):
    """The entry name *cls* declares, read off the class rather than an instance."""
    declared = cls.__dict__.get("format_method")
    if not isinstance(declared, property):
        return None
    return declared.fget(cls.__new__(cls))


class TestThreeSourcesAgree:
    def test_the_package_defines_the_materialized_view_and_introspection_statements(
        self,
    ):
        """A guard on the sweep below: an empty package would pass it silently.

        The set grew once, when the introspection statements arrived: the
        four materialized-view statements and the eleven questions this
        backend asks -- the ten INFORMATION_SCHEMA ones (including ROUTINES)
        and the data-profile family, which reads the rows rather than a view.
        A class added without updating this guard is caught here rather than
        passing the parametrised tests silently.
        """
        assert set(NODES) == {
            f"{BIGQUERY_EXPR_PKG}.statements.materialized_view.BigQueryAlterMaterializedViewSetOptionsStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.materialized_view.BigQueryCreateMaterializedViewReplicaStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.materialized_view.BigQueryCreateMaterializedViewStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.materialized_view.BigQueryDropMaterializedViewStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.partition.BigQueryCreateTableStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.row_access_policy.BigQueryCreateRowAccessPolicyStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.row_access_policy.BigQueryDropAllRowAccessPoliciesStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.row_access_policy.BigQueryDropRowAccessPolicyStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.search_index.BigQueryCreateSearchIndexStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.search_index.BigQueryDropSearchIndexStatement",
            f"{BIGQUERY_EXPR_PKG}.statements.snapshot.BigQueryCreateSnapshotTableStatement",
            f"{BIGQUERY_EXPR_PKG}.objects.table.BigQueryPartitionDecoratedTable",
            f"{BIGQUERY_EXPR_PKG}.query_parts.partition.BigQueryTablePartitionByClause",
            f"{BIGQUERY_EXPR_PKG}.statements.table_options.BigQueryAlterTableSetOptionsStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryDatabaseInfoQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryTableListQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryColumnInfoQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryIndexInfoQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryViewListQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryViewInfoQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryRoutineListQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryColumnDataProfileQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryDatasetListQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryTableOptionsQueryStatement",
            f"{BIGQUERY_EXPR_PKG}.introspection.introspection.BigQueryPartitionListQueryStatement",
        }

    @pytest.mark.parametrize("fqn", sorted(NODES))
    def test_the_entry_is_format_plus_the_kind(self, fqn):
        """§3: kind and entry are one identity, so the entry names the kind."""
        cls = NODES[fqn]
        entry = _declared_entry(cls)
        assert entry is not None, f"{fqn} declares no format_method"
        assert entry == "format_" + cls.kind(), (
            f"{fqn}: class name gives kind {cls.kind()!r}, but the class " f"declares {entry!r}"
        )

    @pytest.mark.parametrize("fqn", sorted(NODES))
    def test_the_kind_starts_with_the_backend_name(self, fqn):
        """§3: the backend name is at the head of a kind it owns."""
        kind = NODES[fqn].kind()
        assert kind.startswith("bigquery_"), kind

    @pytest.mark.parametrize("fqn", sorted(NODES))
    def test_the_class_name_ends_with_its_nature(self, fqn):
        """§3/§6.5: the suffix says the category.

        Statement and Clause nodes carry that nature in both the class name and
        the kind. A backend may also own a relation object (e.g. a partitioned
        table reference); that nature is its own and is not forced to a
        statement/clause suffix.
        """
        cls = NODES[fqn]
        for kind_suffix, name_suffix in (("_statement", "Statement"), ("_clause", "Clause")):
            if cls.__name__.endswith(name_suffix):
                assert cls.kind().endswith(kind_suffix), cls.kind()
                return


class TestTheEntryResolvesAheadOfCore:
    """§11.1: an override placed after the class it overrides never wins."""

    @pytest.mark.parametrize(
        "entry",
        [
            "format_bigquery_create_materialized_view_statement",
            "format_bigquery_drop_materialized_view_statement",
            "format_bigquery_alter_materialized_view_set_options_statement",
            "format_bigquery_create_materialized_view_replica_statement",
        ],
    )
    def test_the_bigquery_mixin_owns_the_entry(self, entry):
        assert getattr(BigQueryDialect, entry).__qualname__.startswith(
            "BigQueryMaterializedViewMixin."
        )

    @pytest.mark.parametrize(
        "entry",
        [
            "format_bigquery_alter_table_set_options_statement",
        ],
    )
    def test_the_table_options_mixin_owns_the_entry(self, entry):
        assert getattr(BigQueryDialect, entry).__qualname__.startswith(
            "BigQueryTableOptionsMixin."
        )

    @pytest.mark.parametrize(
        "entry",
        [
            "format_bigquery_table_partition_by_clause",
            "format_bigquery_create_table_statement",
        ],
    )
    def test_the_partition_mixin_owns_the_entry(self, entry):
        assert getattr(BigQueryDialect, entry).__qualname__.startswith(
            "BigQueryPartitionMixin."
        )

    @pytest.mark.parametrize(
        "entry",
        [
            "format_create_materialized_view_statement",
            "format_drop_materialized_view_statement",
        ],
    )
    def test_the_core_statements_still_reach_the_bigquery_mixin(self, entry):
        """Core's own entry names are BigQuery's answers too, not core's."""
        assert getattr(BigQueryDialect, entry).__qualname__.startswith(
            "BigQueryMaterializedViewMixin."
        )
