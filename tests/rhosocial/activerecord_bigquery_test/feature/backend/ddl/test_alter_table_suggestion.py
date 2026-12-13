# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_alter_table_suggestion.py
"""BigQuery's per-operation ALTER TABLE answers: chains, and refusals.

Offline only: the dialect is constructed directly and no connection is opened.
Every satisfying answer is pinned by exact SQL and by the invariant that each
reported step owns a statement -- a statement-less step is not executable and is
never emitted.  Each operation is its own protocol, so each is asked on its own.
"""

import ast
import inspect
import textwrap

import pytest
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    ColumnConstraint,
    ColumnDefaultConstraint,
    ColumnDefinition,
    ColumnNotNullConstraint,
    CreateTableOptions,
    TableCommentClause,
    TableConstraint,
    TableForeignKeyConstraint,
    TableUniqueConstraint,
)
from rhosocial.activerecord.backend.expression.types import IntegerType, TextType
from rhosocial.activerecord.backend.suggestion import (
    AlterAddColumnRequest,
    AlterAddConstraintRequest,
    AlterAddIndexRequest,
    AlterAddPrimaryKeyRequest,
    AlterAlterSequenceRequest,
    AlterCommentRequest,
    AlterCreateSequenceRequest,
    AlterDropColumnRequest,
    AlterDropConstraintRequest,
    AlterDropIndexRequest,
    AlterDropPrimaryKeyRequest,
    AlterDropSequenceRequest,
    AlterModifyColumnRequest,
    AlterPartitionRequest,
    AlterRenameColumnRequest,
    AlterRenameConstraintRequest,
    AlterRenameIndexRequest,
    AlterRenameTableRequest,
    AlterReorderColumnRequest,
    AlterTableOptionsRequest,
    ChangePointFallback,
    CommentTarget,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableObjectOperation,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.suggestion import alter_table_suggestion as module

OPERATIONS = (
    "add_column",
    "drop_column",
    "rename_column",
    "modify_column",
    "reorder_column",
    "add_index",
    "drop_index",
    "rename_index",
    "add_constraint",
    "drop_constraint",
    "rename_constraint",
    "add_primary_key",
    "drop_primary_key",
    "comment",
    "create_sequence",
    "drop_sequence",
    "alter_sequence",
    "partition",
    "table_options",
    "rename_table",
)


@pytest.fixture
def dialect():
    return BigQueryDialect()


@pytest.fixture
def table(dialect):
    return Table(dialect, "events")


def _column(dialect, name="code", data_type=None, constraints=()):
    return ColumnDefinition(
        dialect,
        name,
        data_type if data_type is not None else TextType(dialect),
        constraints=list(constraints),
    )


def _not_null(dialect):
    return ColumnConstraint(dialect, branch=ColumnNotNullConstraint(dialect))


def _default(dialect, value):
    return ColumnConstraint(dialect, branch=ColumnDefaultConstraint(dialect, value))


def _foreign_key(dialect, name="fk_code", local=("code",), remote=("id",), enforced=False):
    return TableConstraint(
        dialect,
        branch=TableForeignKeyConstraint(
            dialect, list(local), (Table(dialect, "parents"), list(remote))
        ),
        name=name,
        not_enforced=not enforced,
    )


def _sql(answer):
    return [statement.to_sql()[0] for statement in answer.statements]


def _assert_valued(answer):
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert answer.is_actionable
    assert answer.plan_or_none() == answer.statements
    assert answer.statements
    payload = tuple(step.statement for step in answer.steps if step.statement is not None)
    assert len(payload) == len(answer.steps)
    assert answer.statements == payload


def _assert_refused(answer):
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.state is SuggestionValueState.ABSENT
    assert answer.alternatives or answer.fallbacks
    assert answer.reason
    assert answer.steps == ()
    assert answer.statements == ()
    assert not answer.is_actionable


class TestColumnChanges:
    def test_add_column_is_valued_with_its_own_statement(self, dialect, table):
        answer = dialect.suggest_alter_add_column(
            AlterAddColumnRequest(table=table, declaration=_column(dialect))
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ADD COLUMN `code` STRING"]
        assert answer.step_roles == (module.AlterStepRole.ADD_COLUMN,)

    def test_add_column_with_a_position_is_refused(self, dialect, table):
        from rhosocial.activerecord.backend.suggestion import (
            ColumnPosition,
            ColumnPositionKind,
        )

        answer = dialect.suggest_alter_add_column(
            AlterAddColumnRequest(
                table=table,
                declaration=_column(dialect),
                position=ColumnPosition(ColumnPositionKind.AFTER, "id"),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.REBUILD in answer.fallbacks

    def test_drop_column_is_valued_with_its_own_statement(self, dialect, table):
        answer = dialect.suggest_alter_drop_column(
            AlterDropColumnRequest(table=table, name="legacy")
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` DROP COLUMN `legacy`"]
        assert answer.step_roles == (module.AlterStepRole.DROP_COLUMN,)

    def test_rename_column_is_valued_with_its_own_statement(self, dialect, table):
        answer = dialect.suggest_alter_rename_column(
            AlterRenameColumnRequest(table=table, name="old", new_name="new")
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` RENAME COLUMN `old` TO `new`"]
        assert answer.step_roles == (module.AlterStepRole.RENAME_COLUMN,)

    def test_rename_column_without_the_probe_is_refused(self, dialect, table, monkeypatch):
        monkeypatch.setattr(dialect, "supports_rename_column", lambda: False)
        answer = dialect.suggest_alter_rename_column(
            AlterRenameColumnRequest(table=table, name="old", new_name="new")
        )
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.fallbacks

    def test_set_not_null_is_an_alter_column_statement(self, dialect, table):
        answer = dialect.suggest_alter_modify_column(
            AlterModifyColumnRequest(
                table=table,
                name="code",
                old_declaration=_column(dialect),
                new_declaration=_column(dialect, constraints=(_not_null(dialect),)),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ALTER COLUMN `code` SET NOT NULL"]
        assert answer.step_roles == (module.AlterStepRole.MODIFY_COLUMN,)
        assert answer.requires_data is True

    def test_drop_not_null_is_an_alter_column_statement(self, dialect, table):
        answer = dialect.suggest_alter_modify_column(
            AlterModifyColumnRequest(
                table=table,
                name="code",
                old_declaration=_column(dialect, constraints=(_not_null(dialect),)),
                new_declaration=_column(dialect),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ALTER COLUMN `code` DROP NOT NULL"]
        assert answer.requires_data is False

    def test_set_default_is_an_alter_column_statement(self, dialect, table):
        answer = dialect.suggest_alter_modify_column(
            AlterModifyColumnRequest(
                table=table,
                name="code",
                old_declaration=_column(dialect),
                new_declaration=_column(dialect, constraints=(_default(dialect, "x"),)),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ALTER COLUMN `code` SET DEFAULT 'x'"]

    def test_drop_default_is_an_alter_column_statement(self, dialect, table):
        answer = dialect.suggest_alter_modify_column(
            AlterModifyColumnRequest(
                table=table,
                name="code",
                old_declaration=_column(dialect, constraints=(_default(dialect, "x"),)),
                new_declaration=_column(dialect),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ALTER COLUMN `code` DROP DEFAULT"]

    def test_default_and_nullability_build_two_ordered_steps(self, dialect, table):
        answer = dialect.suggest_alter_modify_column(
            AlterModifyColumnRequest(
                table=table,
                name="code",
                old_declaration=_column(dialect),
                new_declaration=_column(
                    dialect,
                    constraints=(_not_null(dialect), _default(dialect, "x")),
                ),
            )
        )
        _assert_valued(answer)
        assert answer.step_roles == (
            module.AlterStepRole.MODIFY_COLUMN,
            module.AlterStepRole.MODIFY_COLUMN,
        )
        assert _sql(answer) == [
            "ALTER TABLE `events` ALTER COLUMN `code` SET NOT NULL",
            "ALTER TABLE `events` ALTER COLUMN `code` SET DEFAULT 'x'",
        ]
        assert answer.failure_policy.value == "stop_and_report"

    def test_type_change_is_refused_with_the_rebuild_route(self, dialect, table):
        answer = dialect.suggest_alter_modify_column(
            AlterModifyColumnRequest(
                table=table,
                name="amount",
                old_declaration=_column(dialect, "amount", IntegerType(dialect)),
                new_declaration=_column(dialect, "amount", TextType(dialect)),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.REBUILD in answer.fallbacks
        assert "no ALTER COLUMN SET DATA TYPE" in answer.reason
        assert answer.requires_data is True

    def test_modify_without_declarations_is_refused(self, dialect, table):
        answer = dialect.suggest_alter_modify_column(
            AlterModifyColumnRequest(table=table, name="code")
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.fallbacks

    def test_reorder_refuses_with_the_rebuild_route(self, dialect, table):
        answer = dialect.suggest_alter_reorder_column(
            AlterReorderColumnRequest(table=table, name="code")
        )
        _assert_refused(answer)
        assert ChangePointFallback.REBUILD in answer.fallbacks
        assert answer.rebuild is None


class TestCommentsAndTableOptions:
    def test_table_description_is_a_set_options_statement(self, dialect, table):
        answer = dialect.suggest_alter_comment(
            AlterCommentRequest(
                table=table,
                target=CommentTarget.TABLE,
                change=TableObjectOperation.ALTER,
                new_text="events table",
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` SET OPTIONS(description = 'events table')"]
        assert answer.step_roles == (module.AlterStepRole.TABLE_OPTIONS,)

    def test_clearing_the_table_description_uses_null(self, dialect, table):
        answer = dialect.suggest_alter_comment(
            AlterCommentRequest(
                table=table,
                target=CommentTarget.TABLE,
                change=TableObjectOperation.ALTER,
                clear=True,
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` SET OPTIONS(description = NULL)"]

    def test_table_option_pairs_are_a_set_options_statement(self, dialect, table):
        answer = dialect.suggest_alter_table_options(
            AlterTableOptionsRequest(table=table, new=(("friendly_name", "events"),))
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` SET OPTIONS(friendly_name = 'events')"]

    def test_create_table_options_comment_is_the_expressible_shape(self, dialect, table):
        answer = dialect.suggest_alter_table_options(
            AlterTableOptionsRequest(
                table=table,
                new=CreateTableOptions(dialect, comment=TableCommentClause(dialect, "noted")),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` SET OPTIONS(description = 'noted')"]

    def test_table_options_without_pairs_are_refused(self, dialect, table):
        answer = dialect.suggest_alter_table_options(
            AlterTableOptionsRequest(table=table, new=object())
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.fallbacks

    def test_column_description_refuses_naming_its_route(self, dialect, table):
        answer = dialect.suggest_alter_comment(
            AlterCommentRequest(
                table=table,
                target=CommentTarget.COLUMN,
                change=TableObjectOperation.ALTER,
                column="code",
                new_text="code column",
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SEPARATE_STATEMENT in answer.fallbacks
        assert "ALTER COLUMN ... SET OPTIONS(description" in answer.reason
        assert "not emitted as a placeholder" in answer.reason

    def test_column_and_table_comments_are_independent_operations(self, dialect, table):
        table_answer = dialect.suggest_alter_comment(
            AlterCommentRequest(
                table=table,
                target=CommentTarget.TABLE,
                change=TableObjectOperation.ALTER,
                new_text="events table",
            )
        )
        column_answer = dialect.suggest_alter_comment(
            AlterCommentRequest(
                table=table,
                target=CommentTarget.COLUMN,
                change=TableObjectOperation.ALTER,
                column="code",
                new_text="code column",
            )
        )
        _assert_valued(table_answer)
        _assert_refused(column_answer)


class TestConstraintChanges:
    def test_a_named_not_enforced_foreign_key_is_added(self, dialect, table):
        answer = dialect.suggest_alter_add_constraint(
            AlterAddConstraintRequest(table=table, declaration=_foreign_key(dialect))
        )
        _assert_valued(answer)
        assert _sql(answer) == [
            "ALTER TABLE `events` ADD CONSTRAINT `fk_code` FOREIGN KEY (`code`) "
            "REFERENCES `parents`(`id`) NOT ENFORCED"
        ]
        assert answer.step_roles == (module.AlterStepRole.ADD_CONSTRAINT,)

    def test_a_named_foreign_key_is_dropped(self, dialect, table):
        answer = dialect.suggest_alter_drop_constraint(
            AlterDropConstraintRequest(table=table, name="fk_code")
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` DROP CONSTRAINT `fk_code`"]

    def test_a_redefined_foreign_key_is_a_drop_then_an_add(self, dialect, table):
        drop = dialect.suggest_alter_drop_constraint(
            AlterDropConstraintRequest(
                table=table,
                name="fk_code",
                old_declaration=_foreign_key(dialect, local=("code",)),
            )
        )
        add = dialect.suggest_alter_add_constraint(
            AlterAddConstraintRequest(
                table=table, declaration=_foreign_key(dialect, local=("other",))
            )
        )
        _assert_valued(drop)
        _assert_valued(add)
        assert _sql(drop) == ["ALTER TABLE `events` DROP CONSTRAINT `fk_code`"]
        assert _sql(add) == [
            "ALTER TABLE `events` ADD CONSTRAINT `fk_code` FOREIGN KEY (`other`) "
            "REFERENCES `parents`(`id`) NOT ENFORCED"
        ]

    def test_a_unique_constraint_cannot_be_added(self, dialect, table):
        answer = dialect.suggest_alter_add_constraint(
            AlterAddConstraintRequest(
                table=table,
                declaration=TableConstraint(
                    dialect,
                    branch=TableUniqueConstraint(dialect, ["code"]),
                    name="uq_code",
                ),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.fallbacks

    def test_an_enforced_foreign_key_is_refused(self, dialect, table):
        answer = dialect.suggest_alter_add_constraint(
            AlterAddConstraintRequest(table=table, declaration=_foreign_key(dialect, enforced=True))
        )
        _assert_refused(answer)
        assert ChangePointFallback.OTHER_CLAUSE in answer.fallbacks

    def test_an_unnamed_foreign_key_is_refused(self, dialect, table):
        answer = dialect.suggest_alter_add_constraint(
            AlterAddConstraintRequest(table=table, declaration=_foreign_key(dialect, name=None))
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_FIELD in answer.fallbacks

    def test_a_foreign_key_without_a_live_declaration_is_refused(self, dialect, table):
        answer = dialect.suggest_alter_add_constraint(AlterAddConstraintRequest(table=table))
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.fallbacks

    def test_a_constraint_rename_is_a_migration_route(self, dialect, table):
        answer = dialect.suggest_alter_rename_constraint(
            AlterRenameConstraintRequest(table=table, name="fk_code", new_name="fk_other")
        )
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.fallbacks

    def test_a_primary_key_add_is_a_migration_route(self, dialect, table):
        answer = dialect.suggest_alter_add_primary_key(AlterAddPrimaryKeyRequest(table=table))
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.fallbacks

    def test_a_primary_key_drop_is_a_migration_route(self, dialect, table):
        answer = dialect.suggest_alter_drop_primary_key(
            AlterDropPrimaryKeyRequest(table=table, name="pk_events")
        )
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.fallbacks


class TestIndexAndSequenceRefusals:
    @pytest.mark.parametrize(
        "call",
        (
            lambda dialect, table: dialect.suggest_alter_add_index(
                AlterAddIndexRequest(table=table)
            ),
            lambda dialect, table: dialect.suggest_alter_drop_index(
                AlterDropIndexRequest(table=table, name="idx_code")
            ),
            lambda dialect, table: dialect.suggest_alter_rename_index(
                AlterRenameIndexRequest(table=table, name="idx_code", new_name="idx_other")
            ),
        ),
        ids=("add", "drop", "rename"),
    )
    def test_an_index_change_names_the_search_index_route(self, dialect, table, call):
        answer = call(dialect, table)
        _assert_refused(answer)
        assert ChangePointFallback.SEPARATE_STATEMENT in answer.fallbacks
        assert "CREATE SEARCH INDEX" in answer.reason
        assert "no ALTER TABLE ... INDEX" in answer.reason
        assert answer.statements == ()

    @pytest.mark.parametrize(
        "call",
        (
            lambda dialect: dialect.suggest_alter_create_sequence(
                AlterCreateSequenceRequest(name="ev_seq")
            ),
            lambda dialect: dialect.suggest_alter_drop_sequence(
                AlterDropSequenceRequest(name="ev_seq")
            ),
            lambda dialect: dialect.suggest_alter_alter_sequence(
                AlterAlterSequenceRequest(name="ev_seq")
            ),
        ),
        ids=("create", "drop", "alter"),
    )
    def test_a_sequence_change_is_a_migration_route(self, dialect, call):
        answer = call(dialect)
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.fallbacks


class TestPartitionRefusal:
    def test_partition_change_refuses_without_a_placeholder_rebuild(self, dialect, table):
        answer = dialect.suggest_alter_partition(AlterPartitionRequest(table=table))
        _assert_refused(answer)
        assert answer.rebuild is None
        assert ChangePointFallback.REBUILD in answer.fallbacks
        assert ChangePointFallback.AUTHORISED_PLAN in answer.fallbacks
        assert answer.requires_data is True


class TestRenameTable:
    def test_rename_is_valued(self, dialect, table):
        answer = dialect.suggest_alter_rename_table(
            AlterRenameTableRequest(table=table, new_name="events_v2")
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` RENAME TO `events_v2`"]
        assert answer.step_roles == (module.AlterStepRole.RENAME_TABLE,)

    def test_a_missing_rename_capability_is_refused(self, dialect, table, monkeypatch):
        monkeypatch.setattr(dialect, "supports_rename_table", lambda: False)
        answer = dialect.suggest_alter_rename_table(
            AlterRenameTableRequest(table=table, new_name="events_v2")
        )
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.fallbacks


class TestMissingTable:
    def test_a_missing_table_reference_is_refused(self, dialect):
        answer = dialect.suggest_alter_drop_column(AlterDropColumnRequest(table=None, name="code"))
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.fallbacks
        # The request contract rejects a bare string at construction, so this is
        # the defensive answer for the one Table-less request it will accept.
        assert answer.statements == ()

    def test_rename_without_a_table_is_refused(self, dialect):
        answer = dialect.suggest_alter_rename_table(
            AlterRenameTableRequest(table=None, new_name="events_v2")
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.fallbacks


class TestContract:
    def test_a_satisfying_answer_never_claims_absorbed(self, dialect, table):
        answer = dialect.suggest_alter_add_column(
            AlterAddColumnRequest(table=table, declaration=_column(dialect))
        )
        assert answer.state is not SuggestionValueState.ABSORBED
        _assert_valued(answer)

    def test_every_refusal_reports_the_requested_properties_unhonoured(self, dialect, table):
        request = AlterDropIndexRequest(table=table, name="idx_code")
        answer = dialect.suggest_alter_drop_index(request)
        _assert_refused(answer)
        assert answer.reports_cover(request.requested)
        assert all(report.honoured is False for report in answer.property_reports)
        assert all(report.reason for report in answer.property_reports)

    def test_every_valued_answer_respects_the_payload_invariant(self, dialect, table):
        """A step without its own statement is never reported as a satisfying answer."""
        answer = dialect.suggest_alter_modify_column(
            AlterModifyColumnRequest(
                table=table,
                name="code",
                old_declaration=_column(dialect),
                new_declaration=_column(
                    dialect, constraints=(_not_null(dialect), _default(dialect, "x"))
                ),
            )
        )
        _assert_valued(answer)
        assert len(answer.statements) == len(answer.steps)

    def test_every_operation_is_its_own_protocol_method(self):
        for operation in OPERATIONS:
            assert hasattr(module.BigQueryAlterTableSuggestionMixin, f"suggest_alter_{operation}")
        assert not hasattr(module.BigQueryAlterTableSuggestionMixin, "suggest_alter_table")

    def test_the_module_adds_no_private_helper(self):
        """Construction stays inside the per-operation methods."""
        module_functions = [
            name
            for name, value in vars(module).items()
            if inspect.isfunction(value)
            and value.__module__ == module.__name__
            and name.startswith("_")
        ]
        class_helpers = [
            name
            for name in vars(module.BigQueryAlterTableSuggestionMixin)
            if name.startswith("_") and not name.startswith("__")
        ]
        nested_defs = []
        for operation in OPERATIONS:
            method = getattr(module.BigQueryAlterTableSuggestionMixin, f"suggest_alter_{operation}")
            tree = ast.parse(textwrap.dedent(inspect.getsource(method)))
            nested_defs.extend(
                node.name
                for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name != method.__name__
            )
        assert module_functions == []
        assert class_helpers == []
        assert nested_defs == []
