# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_change_suggestions.py
"""BigQuery's four migration change-point suggestions.

Each family takes its own frozen request and returns its own frozen answer:
``status`` / ``state``, an ordered operation chain, typed ``ChangePointFallback``
alternatives, a reason and property reports. The actionable constraint answer
reuses existing nodes and is pinned here by exact SQL. Requests that carry no
change answer ``satisfied/absent`` -- never a refusal. Evidence source for all
of them:

    https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language
"""

import dataclasses
import inspect
import re

import pytest
from rhosocial.activerecord.backend.expression import AlterTableStatement, Column
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements.ddl_partition import (
    PartitionByRangeClause,
)
from rhosocial.activerecord.backend.expression.statements.ddl_table import (
    ColumnDefinition,
    CreateTableStatement,
    TableConstraint,
    TableForeignKeyConstraint,
    TablePrimaryKeyConstraint,
)
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.suggestion import (
    ChangePointFallback,
    ChangePointSuggestionResolution,
    ColumnReorderRequest,
    ColumnReorderSuggestion,
    PartitionSchemeChangeRequest,
    PartitionSchemeChangeSuggestion,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableConstraintChangeRequest,
    TableConstraintChangeSuggestion,
    TableIndexChangeRequest,
    TableIndexChangeSuggestion,
    resolve_change_point,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    ColumnReorderSuggestionSupport,
    PartitionSchemeChangeSuggestionSupport,
    TableConstraintChangeSuggestionSupport,
    TableIndexChangeSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.expression import (
    BigQueryCreateTableStatement,
    BigQueryTablePartitionByClause,
)
from rhosocial.activerecord.backend.impl.bigquery.suggestion import change_suggestions as module

PROTOCOL_METHODS = (
    (ColumnReorderSuggestionSupport, "suggest_column_reorder"),
    (TableConstraintChangeSuggestionSupport, "suggest_table_constraint_change"),
    (TableIndexChangeSuggestionSupport, "suggest_table_index_change"),
    (PartitionSchemeChangeSuggestionSupport, "suggest_partition_scheme_change"),
)


@pytest.fixture
def dialect():
    return BigQueryDialect()


def _fk(dialect, name="fk_a", local=("a",), remote=("id",), table="p", not_enforced=True):
    return TableConstraint(
        dialect,
        branch=TableForeignKeyConstraint(
            dialect, list(local), (Table(dialect, table), list(remote))
        ),
        name=name,
        not_enforced=not_enforced,
    )


def _sql(answer):
    return [operation.to_sql()[0] for operation in answer.operations]


def _create(dialect, *, table="events", partition_by=None, partition=None, schema_name=None):
    return BigQueryCreateTableStatement(
        dialect,
        Table(dialect, table, schema_name=schema_name),
        [ColumnDefinition(dialect, "id", IntegerType(dialect))],
        partition=partition,
        partition_by=partition_by,
    )


_DESTRUCTIVE_DROP_CLASSES = {"DropTableStatement", "DropSchemaStatement"}


def _assert_no_destructive_drop(answer):
    """Pin the safety rule: no returned expression drops a table or a schema.

    Each expression is checked twice -- by its class name and by its rendered
    SQL -- so a rebuild smuggled in through either route is caught.
    """
    for operation in answer.operations:
        assert type(operation).__name__ not in _DESTRUCTIVE_DROP_CLASSES
        sql = operation.to_sql()[0]
        for statement in sql.split(";"):
            assert not re.match(r"^\s*DROP\s+(TABLE|SCHEMA)\b", statement, re.IGNORECASE), sql


def _report_names(answer):
    return [report.name for report in answer.property_reports]


def _assert_refusal(answer, alternatives):
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.state is SuggestionValueState.ABSENT
    assert not answer.operations
    assert answer.alternatives == alternatives
    assert all(isinstance(kind, ChangePointFallback) for kind in answer.alternatives)
    assert answer.reason
    for report in answer.property_reports:
        assert report.honoured is False
        assert report.reason


class TestProtocolRegistration:
    @pytest.mark.parametrize("protocol,method", PROTOCOL_METHODS)
    def test_dialect_advertises_every_protocol(self, dialect, protocol, method):
        assert isinstance(dialect, protocol)
        assert callable(getattr(dialect, method))

    @pytest.mark.parametrize("protocol,method", PROTOCOL_METHODS)
    def test_answers_are_declared_in_this_backend(self, dialect, protocol, method):
        declaring = next(cls for cls in type(dialect).__mro__ if method in cls.__dict__)
        assert declaring.__module__.startswith("rhosocial.activerecord.backend.impl.bigquery")

    def test_module_records_the_evidence_for_each_answer(self):
        doc = inspect.getdoc(module) or ""
        for phrase in (
            "no position\n  marker",
            "Only a\n  table-level foreign key is nameable",
            "CREATE SEARCH INDEX",
            "there is no statement that alters a table's partitioning scheme",
        ):
            assert phrase in doc, f"the module must record the evidence: {phrase!r}"


class TestRequestAndAnswerSeparation:
    _PAIRS = (
        (ColumnReorderRequest, ColumnReorderSuggestion),
        (TableConstraintChangeRequest, TableConstraintChangeSuggestion),
        (TableIndexChangeRequest, TableIndexChangeSuggestion),
        (PartitionSchemeChangeRequest, PartitionSchemeChangeSuggestion),
    )

    @pytest.mark.parametrize("request_class,answer_class", _PAIRS)
    def test_request_and_answer_are_two_frozen_values(self, request_class, answer_class):
        assert request_class is not answer_class
        assert dataclasses.is_dataclass(request_class)
        assert dataclasses.is_dataclass(answer_class)
        assert request_class.__dataclass_params__.frozen
        assert answer_class.__dataclass_params__.frozen
        request_fields = {field.name for field in dataclasses.fields(request_class)}
        for forbidden in (
            "operations",
            "alternatives",
            "reason",
            "property_reports",
            "status",
            "state",
        ):
            assert forbidden not in request_fields

    @pytest.mark.parametrize("request_class,answer_class", _PAIRS)
    def test_the_resolution_is_typed(self, dialect, request_class, answer_class):
        resolution = resolve_change_point(dialect, request_class(table_name="t"))
        assert isinstance(resolution, ChangePointSuggestionResolution)
        assert resolution.implemented is True
        assert isinstance(resolution.answer, answer_class)


class TestNoChange:
    """A request with no old/new facts is no change: satisfied/absent."""

    @pytest.mark.parametrize(
        "request_class",
        (
            ColumnReorderRequest,
            TableConstraintChangeRequest,
            TableIndexChangeRequest,
            PartitionSchemeChangeRequest,
        ),
    )
    def test_no_facts_is_absent_not_refused(self, dialect, request_class):
        answer = resolve_change_point(dialect, request_class(table_name="t")).answer
        assert answer.status is SuggestionAnswerStatus.SATISFIED
        assert answer.state is SuggestionValueState.ABSENT
        assert not answer.operations

    def test_equal_column_orders_are_no_change(self, dialect):
        answer = dialect.suggest_column_reorder(
            ColumnReorderRequest(table_name="t", old_order=("a", "b"), new_order=("a", "b"))
        )
        assert answer.state is SuggestionValueState.ABSENT

    def test_equal_partition_schemes_are_no_change(self, dialect):
        clause = BigQueryTablePartitionByClause(dialect, "DATE(ts)")
        answer = dialect.suggest_partition_scheme_change(
            PartitionSchemeChangeRequest(table_name="t", old_partition=clause, new_partition=clause)
        )
        assert answer.state is SuggestionValueState.ABSENT


class TestColumnReorder:
    def test_reorder_is_explicitly_refused(self, dialect):
        """GoogleSQL has no FIRST / AFTER / BEFORE clause and no reorder node."""
        request = ColumnReorderRequest(
            table_name="t",
            old_order=("a", "b"),
            new_order=("b", "a"),
            reordered_columns=("a", "b"),
        )
        answer = dialect.suggest_column_reorder(request)
        assert isinstance(answer, ColumnReorderSuggestion)
        _assert_refusal(answer, (ChangePointFallback.REBUILD,))
        assert _report_names(answer) == ["table_name", "old_fields", "new_fields"]
        assert "recreate the table with the new column order" in answer.reason


class TestConstraintChange:
    def test_adds_a_named_foreign_key(self, dialect):
        """Existing nodes render the documented ADD FOREIGN KEY production."""
        request = TableConstraintChangeRequest(table_name="t", new_constraints=(_fk(dialect),))
        answer = dialect.suggest_table_constraint_change(request)
        assert answer.state is SuggestionValueState.VALUED
        assert _sql(answer) == [
            "ALTER TABLE `t` ADD CONSTRAINT `fk_a` FOREIGN KEY (`a`) "
            "REFERENCES `p`(`id`) NOT ENFORCED"
        ]
        assert all(isinstance(op, AlterTableStatement) for op in answer.operations)
        assert all(op.action is not None for op in answer.operations)

    def test_drops_a_named_foreign_key(self, dialect):
        """DROP CONSTRAINT IF EXISTS is the documented mirror of ADD."""
        request = TableConstraintChangeRequest(table_name="t", old_constraints=(_fk(dialect),))
        answer = dialect.suggest_table_constraint_change(request)
        assert _sql(answer) == ["ALTER TABLE `t` DROP CONSTRAINT IF EXISTS `fk_a`"]
        assert all(op.action is not None for op in answer.operations)

    def test_redefinition_drops_before_adding(self, dialect):
        """There is no ALTER CONSTRAINT, so a changed FK is drop then add."""
        request = TableConstraintChangeRequest(
            table_name="t",
            old_constraints=(_fk(dialect, local=("a",)),),
            new_constraints=(_fk(dialect, local=("b",)),),
        )
        answer = dialect.suggest_table_constraint_change(request)
        assert _sql(answer) == [
            "ALTER TABLE `t` DROP CONSTRAINT IF EXISTS `fk_a`",
            "ALTER TABLE `t` ADD CONSTRAINT `fk_a` FOREIGN KEY (`b`) "
            "REFERENCES `p`(`id`) NOT ENFORCED",
        ]
        assert all(op.action is not None for op in answer.operations)

    def test_unchanged_foreign_key_is_no_answer(self, dialect):
        """Equal declarations need no statement: satisfied/absent."""
        request = TableConstraintChangeRequest(
            table_name="t",
            old_constraints=(_fk(dialect),),
            new_constraints=(_fk(dialect),),
        )
        answer = dialect.suggest_table_constraint_change(request)
        assert answer.status is SuggestionAnswerStatus.SATISFIED
        assert answer.state is SuggestionValueState.ABSENT
        assert not answer.operations

    _REFUSALS = (
        (
            "frozen",
            lambda d: TableConstraintChangeRequest(
                table_name="t", old_constraints=(("params", (("name", "fk_a"),)),)
            ),
            ChangePointFallback.SUPPLY_DECLARATION,
            "declare the constraints as live TableConstraint objects",
        ),
        (
            "primary-key",
            lambda d: TableConstraintChangeRequest(
                table_name="t",
                new_constraints=(TableConstraint(d, branch=TablePrimaryKeyConstraint(d, ["a"])),),
            ),
            ChangePointFallback.SUPPLY_DECLARATION,
            "declare the constraint at CREATE time instead",
        ),
        (
            "unnamed",
            lambda d: TableConstraintChangeRequest(
                table_name="t", new_constraints=(_fk(d, name=""),)
            ),
            ChangePointFallback.SUPPLY_FIELD,
            "give the foreign key a name",
        ),
        (
            "enforced",
            lambda d: TableConstraintChangeRequest(
                table_name="t", new_constraints=(_fk(d, not_enforced=False),)
            ),
            ChangePointFallback.OTHER_CLAUSE,
            "declare the foreign key NOT ENFORCED",
        ),
        (
            "missing-table",
            lambda d: TableConstraintChangeRequest(table_name="", new_constraints=(_fk(d),)),
            ChangePointFallback.SUPPLY_FIELD,
            "set table_name on the change point",
        ),
    )

    @pytest.mark.parametrize(
        "factory,alternative,prose",
        [case[1:] for case in _REFUSALS],
        ids=[case[0] for case in _REFUSALS],
    )
    def test_refusals_are_explained(self, dialect, factory, alternative, prose):
        answer = dialect.suggest_table_constraint_change(factory(dialect))
        _assert_refusal(answer, (alternative,))
        assert prose in answer.reason
        assert _report_names(answer) == [
            "table_name",
            "old_constraints",
            "new_constraints",
        ]

    def test_grammar_facts_are_the_pinned_probes(self, dialect):
        """Evidence for the supported half, already verified in this package."""
        assert dialect.supports_add_constraint() is True
        assert dialect.supports_table_add_foreign_key_constraint() is True
        assert dialect.supports_table_add_primary_key_constraint() is False
        assert dialect.supports_drop_constraint() is True
        assert dialect.supports_drop_constraint_if_exists() is True
        assert dialect.supports_table_rename_constraint() is False


class TestIndexChange:
    def test_index_change_is_explicitly_refused(self, dialect):
        """Only SEARCH / AI INDEX exist, and no node models them."""
        request = TableIndexChangeRequest(
            table_name="t", new_indexes=(("params", (("name", "i"),)),)
        )
        answer = dialect.suggest_table_index_change(request)
        assert isinstance(answer, TableIndexChangeSuggestion)
        _assert_refusal(answer, (ChangePointFallback.REBUILD,))
        assert _report_names(answer) == [
            "table_name",
            "old_indexes",
            "new_indexes",
        ]

    def test_the_refusal_rests_on_the_verified_index_probes(self, dialect):
        assert dialect.supports_create_index() is False
        assert dialect.supports_drop_index() is False
        assert dialect.supports_alter_table_index_actions() is False
        for formatter in (
            "format_create_search_index_statement",
            "format_drop_search_index_statement",
        ):
            assert not hasattr(dialect, formatter)


_SCHEME_NEW_PARTITIONS = (
    lambda d: BigQueryTablePartitionByClause(d, "DATE(created_at)"),
    lambda d: _create(
        d, partition_by=BigQueryTablePartitionByClause(d, "DATE(created_at)", ["id"])
    ),
    lambda d: CreateTableStatement(
        d, Table(d, "events"), [ColumnDefinition(d, "id", IntegerType(d))]
    ),
    lambda d: _create(
        d,
        schema_name="app",
        partition_by=BigQueryTablePartitionByClause(d, "DATE(created_at)"),
    ),
    lambda d: _create(d, table="other"),
    lambda d: _create(d, partition=PartitionByRangeClause(d, [Column(d, "ts")])),
    lambda d: ("params", (("partition_expression", "DATE(ts)"),)),
    lambda d: "DATE(ts)",
)
_SCHEME_NEW_PARTITION_IDS = (
    "bigquery-clause",
    "full-rebuild-add-partition",
    "full-rebuild-remove-partition",
    "qualified-full-rebuild",
    "other-table",
    "core-range-clause",
    "frozen",
    "string",
)


class TestPartitionSchemeChange:
    """Safety: no answer may offer a destructive table rebuild.

    ``resolve_change_point`` hands returned expressions to a caller that
    appends them verbatim to the executable statement list, so a ``DROP TABLE``
    + ``CREATE TABLE`` chain would delete every row when applied. The refusal
    is therefore total, not conditional on the shape of the request.
    """

    @pytest.mark.parametrize("factory", _SCHEME_NEW_PARTITIONS, ids=_SCHEME_NEW_PARTITION_IDS)
    def test_every_scheme_change_is_explicitly_refused(self, dialect, factory):
        request = PartitionSchemeChangeRequest(
            table_name="events",
            old_partition=BigQueryTablePartitionByClause(dialect, "DATE(ts)"),
            new_partition=factory(dialect),
        )
        answer = dialect.suggest_partition_scheme_change(request)
        assert isinstance(answer, PartitionSchemeChangeSuggestion)
        _assert_refusal(
            answer,
            (ChangePointFallback.REBUILD, ChangePointFallback.AUTHORISED_PLAN),
        )
        assert _report_names(answer) == [
            "table_name",
            "old_partition",
            "new_partition",
        ]

    @pytest.mark.parametrize("factory", _SCHEME_NEW_PARTITIONS, ids=_SCHEME_NEW_PARTITION_IDS)
    def test_no_answer_contains_a_destructive_drop(self, dialect, factory):
        request = PartitionSchemeChangeRequest(table_name="events", new_partition=factory(dialect))
        answer = dialect.suggest_partition_scheme_change(request)
        assert not answer.operations
        _assert_no_destructive_drop(answer)

    def test_complete_rebuild_projection_is_refused_without_a_drop(self, dialect):
        """The shape that used to render DROP + CREATE now refuses outright."""
        new = _create(
            dialect,
            partition_by=BigQueryTablePartitionByClause(dialect, "DATE(created_at)", ["id"]),
        )
        request = PartitionSchemeChangeRequest(
            table_name="events",
            old_partition=BigQueryTablePartitionByClause(dialect, "DATE(ts)"),
            new_partition=new,
        )
        answer = dialect.suggest_partition_scheme_change(request)
        _assert_refusal(
            answer,
            (ChangePointFallback.REBUILD, ChangePointFallback.AUTHORISED_PLAN),
        )
        _assert_no_destructive_drop(answer)

    def test_docstring_states_the_safety_rationale(self, dialect):
        """The refusal documents why the destructive rebuild is not offered."""
        doc = inspect.getdoc(dialect.suggest_partition_scheme_change) or ""
        for phrase in (
            "BigQuery has no in-place ALTER of the partition scheme",
            "``DROP TABLE`` + ``CREATE TABLE``",
            "destructive",
            "data-preserving rebuild must be a separate",
            "explicitly authorized migration plan",
        ):
            assert phrase in doc, f"the refusal must be documented: {phrase!r}"
