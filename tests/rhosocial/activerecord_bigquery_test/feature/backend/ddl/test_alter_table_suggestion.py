# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_alter_table_suggestion.py
"""BigQuery's ALTER TABLE plan: the complete chain, and the refusals.

Offline only: the dialect is constructed directly and no connection is opened.
Every satisfying answer is pinned by exact SQL and by the invariant that each
reported step owns a statement -- a statement-less step is not executable and is
never emitted.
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
)
from rhosocial.activerecord.backend.expression.types import IntegerType, TextType
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.suggestion import (
    alter_table_suggestion as module,
)
from rhosocial.activerecord.backend.suggestion import (
    AlterTableProperty,
    AlterTableRequest,
    AlterStepRole,
    ChangePointFallback,
    ColumnChangeShape,
    CommentChangeShape,
    CommentTarget,
    ConstraintChangeShape,
    ConstraintKind,
    IndexChangeShape,
    SequenceChangeShape,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableObjectOperation,
    TableOptionsChangeShape,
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
    assert answer.alternatives
    assert answer.reason
    assert answer.steps == ()
    assert answer.statements == ()
    assert not answer.is_actionable


class TestColumnChanges:
    def test_add_column_is_valued_with_its_own_statement(self, dialect, table):
        request = AlterTableRequest(
            table=table,
            columns=(
                ColumnChangeShape(
                    "code",
                    TableObjectOperation.CREATE,
                    new_declaration=_column(dialect),
                ),
            ),
            requested=(AlterTableProperty.COLUMNS,),
        )
        answer = dialect.suggest_alter_table(request)
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ADD COLUMN `code` STRING"]
        assert answer.step_roles == (AlterStepRole.ADD_COLUMN,)

    def test_drop_column_is_valued_with_its_own_statement(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(ColumnChangeShape("legacy", TableObjectOperation.DROP),),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` DROP COLUMN `legacy`"]
        assert answer.step_roles == (AlterStepRole.DROP_COLUMN,)

    def test_rename_column_is_valued_with_its_own_statement(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "old",
                        TableObjectOperation.RENAME,
                        new_name="new",
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` RENAME COLUMN `old` TO `new`"]
        assert answer.step_roles == (AlterStepRole.RENAME_COLUMN,)

    def test_set_not_null_is_an_alter_column_statement(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "code",
                        TableObjectOperation.ALTER,
                        old_declaration=_column(dialect),
                        new_declaration=_column(dialect, constraints=(_not_null(dialect),)),
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ALTER COLUMN `code` SET NOT NULL"]
        assert answer.step_roles == (AlterStepRole.MODIFY_COLUMN,)
        assert answer.requires_data is True

    def test_drop_not_null_is_an_alter_column_statement(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "code",
                        TableObjectOperation.ALTER,
                        old_declaration=_column(dialect, constraints=(_not_null(dialect),)),
                        new_declaration=_column(dialect),
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ALTER COLUMN `code` DROP NOT NULL"]
        assert answer.requires_data is False

    def test_set_default_is_an_alter_column_statement(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "code",
                        TableObjectOperation.ALTER,
                        old_declaration=_column(dialect),
                        new_declaration=_column(dialect, constraints=(_default(dialect, "x"),)),
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ALTER COLUMN `code` SET DEFAULT 'x'"]

    def test_drop_default_is_an_alter_column_statement(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "code",
                        TableObjectOperation.ALTER,
                        old_declaration=_column(dialect, constraints=(_default(dialect, "x"),)),
                        new_declaration=_column(dialect),
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` ALTER COLUMN `code` DROP DEFAULT"]

    def test_default_and_nullability_build_two_ordered_steps(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "code",
                        TableObjectOperation.ALTER,
                        old_declaration=_column(dialect),
                        new_declaration=_column(
                            dialect,
                            constraints=(_not_null(dialect), _default(dialect, "x")),
                        ),
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert answer.step_roles == (
            AlterStepRole.MODIFY_COLUMN,
            AlterStepRole.MODIFY_COLUMN,
        )
        assert _sql(answer) == [
            "ALTER TABLE `events` ALTER COLUMN `code` SET NOT NULL",
            "ALTER TABLE `events` ALTER COLUMN `code` SET DEFAULT 'x'",
        ]

    def test_mixed_chain_drops_adds_and_renames_in_order(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "code",
                        TableObjectOperation.CREATE,
                        new_declaration=_column(dialect),
                    ),
                    ColumnChangeShape("legacy", TableObjectOperation.DROP),
                ),
                rename="events_v2",
                requested=(AlterTableProperty.COLUMNS, AlterTableProperty.TABLE),
            )
        )
        _assert_valued(answer)
        assert answer.step_roles == (
            AlterStepRole.DROP_COLUMN,
            AlterStepRole.ADD_COLUMN,
            AlterStepRole.RENAME_TABLE,
        )
        assert _sql(answer) == [
            "ALTER TABLE `events` DROP COLUMN `legacy`",
            "ALTER TABLE `events` ADD COLUMN `code` STRING",
            "ALTER TABLE `events` RENAME TO `events_v2`",
        ]
        assert answer.failure_policy.value == "stop_and_report"


class TestCommentsAndTableOptions:
    def test_table_description_is_a_set_options_statement(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                comments=(
                    CommentChangeShape(
                        CommentTarget.TABLE,
                        TableObjectOperation.ALTER,
                        new_text="events table",
                    ),
                ),
                requested=(AlterTableProperty.COMMENTS,),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` SET OPTIONS(description = 'events table')"]
        assert answer.step_roles == (AlterStepRole.TABLE_OPTIONS,)

    def test_clearing_the_table_description_uses_null(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                comments=(
                    CommentChangeShape(
                        CommentTarget.TABLE,
                        TableObjectOperation.ALTER,
                        clear=True,
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` SET OPTIONS(description = NULL)"]

    def test_table_option_pairs_are_a_set_options_statement(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                table_options=TableOptionsChangeShape(new=(("friendly_name", "events"),)),
                requested=(AlterTableProperty.TABLE_OPTIONS,),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` SET OPTIONS(friendly_name = 'events')"]

    def test_create_table_options_comment_is_the_expressible_shape(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                table_options=TableOptionsChangeShape(
                    new=CreateTableOptions(dialect, comment=TableCommentClause(dialect, "noted"))
                ),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` SET OPTIONS(description = 'noted')"]

    def test_table_options_without_pairs_are_refused(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                table_options=TableOptionsChangeShape(new=object()),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives

    def test_column_description_refuses_naming_its_route(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                comments=(
                    CommentChangeShape(
                        CommentTarget.COLUMN,
                        TableObjectOperation.ALTER,
                        column="code",
                        new_text="code column",
                    ),
                ),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SEPARATE_STATEMENT in answer.alternatives
        assert "ALTER COLUMN ... SET OPTIONS(description" in answer.reason
        assert "not emitted as a placeholder" in answer.reason

    def test_mixed_column_and_table_comment_refuses_the_whole_chain(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                comments=(
                    CommentChangeShape(
                        CommentTarget.TABLE,
                        TableObjectOperation.ALTER,
                        new_text="events table",
                    ),
                    CommentChangeShape(
                        CommentTarget.COLUMN,
                        TableObjectOperation.ALTER,
                        column="code",
                        new_text="code column",
                    ),
                ),
            )
        )
        _assert_refused(answer)


class TestConstraintChanges:
    def test_a_named_not_enforced_foreign_key_is_added(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                constraints=(
                    ConstraintChangeShape(
                        ConstraintKind.FOREIGN_KEY,
                        TableObjectOperation.CREATE,
                        name="fk_code",
                        columns=("code",),
                        declaration=_foreign_key(dialect),
                    ),
                ),
                requested=(AlterTableProperty.CONSTRAINTS,),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == [
            "ALTER TABLE `events` ADD CONSTRAINT `fk_code` FOREIGN KEY (`code`) "
            "REFERENCES `parents`(`id`) NOT ENFORCED"
        ]
        assert answer.step_roles == (AlterStepRole.ADD_CONSTRAINT,)

    def test_a_named_foreign_key_is_dropped(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                constraints=(
                    ConstraintChangeShape(
                        ConstraintKind.FOREIGN_KEY,
                        TableObjectOperation.DROP,
                        name="fk_code",
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert _sql(answer) == ["ALTER TABLE `events` DROP CONSTRAINT `fk_code`"]

    def test_a_redefined_foreign_key_drops_before_adding(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                constraints=(
                    ConstraintChangeShape(
                        ConstraintKind.FOREIGN_KEY,
                        TableObjectOperation.ALTER,
                        name="fk_code",
                        old_declaration=_foreign_key(dialect, local=("code",)),
                        declaration=_foreign_key(dialect, local=("other",)),
                    ),
                ),
            )
        )
        _assert_valued(answer)
        assert answer.step_roles == (
            AlterStepRole.DROP_CONSTRAINT,
            AlterStepRole.ADD_CONSTRAINT,
        )
        assert _sql(answer) == [
            "ALTER TABLE `events` DROP CONSTRAINT `fk_code`",
            "ALTER TABLE `events` ADD CONSTRAINT `fk_code` FOREIGN KEY (`other`) "
            "REFERENCES `parents`(`id`) NOT ENFORCED",
        ]

    def test_a_unique_constraint_cannot_be_added(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                constraints=(
                    ConstraintChangeShape(
                        ConstraintKind.UNIQUE,
                        TableObjectOperation.CREATE,
                        name="uq_code",
                        columns=("code",),
                    ),
                ),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.alternatives

    def test_an_enforced_foreign_key_is_refused(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                constraints=(
                    ConstraintChangeShape(
                        ConstraintKind.FOREIGN_KEY,
                        TableObjectOperation.CREATE,
                        name="fk_code",
                        columns=("code",),
                        declaration=_foreign_key(dialect, enforced=True),
                    ),
                ),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.OTHER_CLAUSE in answer.alternatives

    def test_an_unnamed_foreign_key_is_refused(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                constraints=(
                    ConstraintChangeShape(
                        ConstraintKind.FOREIGN_KEY,
                        TableObjectOperation.CREATE,
                        declaration=_foreign_key(dialect, name=None),
                    ),
                ),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_FIELD in answer.alternatives

    def test_a_foreign_key_without_a_live_declaration_is_refused(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                constraints=(
                    ConstraintChangeShape(
                        ConstraintKind.FOREIGN_KEY,
                        TableObjectOperation.CREATE,
                        name="fk_code",
                        columns=("code",),
                    ),
                ),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives


class TestRefusals:
    def test_type_change_refuses_with_the_rebuild_route(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "amount",
                        TableObjectOperation.ALTER,
                        old_declaration=_column(dialect, "amount", IntegerType(dialect)),
                        new_declaration=_column(dialect, "amount", TextType(dialect)),
                    ),
                ),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.REBUILD in answer.alternatives
        assert "no ALTER COLUMN SET DATA TYPE" in answer.reason
        assert answer.requires_data is True

    def test_reorder_refuses_with_the_rebuild_route(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(ColumnChangeShape("code", TableObjectOperation.REORDER),),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.REBUILD in answer.alternatives
        assert answer.rebuild is None

    def test_partition_change_refuses_without_a_placeholder_rebuild(self, dialect, table):
        answer = dialect.suggest_alter_table(AlterTableRequest(table=table, partition=object()))
        _assert_refused(answer)
        assert answer.rebuild is None
        assert ChangePointFallback.REBUILD in answer.alternatives
        assert ChangePointFallback.AUTHORISED_PLAN in answer.alternatives
        assert answer.requires_data is True

    def test_index_change_names_the_search_index_route(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                indexes=(IndexChangeShape("idx_code", TableObjectOperation.CREATE),),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SEPARATE_STATEMENT in answer.alternatives
        assert "CREATE SEARCH INDEX" in answer.reason
        assert "no ALTER TABLE ... INDEX" in answer.reason
        assert answer.statements == ()

    def test_primary_key_change_is_a_migration_route(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                primary_key=ConstraintChangeShape(
                    ConstraintKind.PRIMARY_KEY,
                    TableObjectOperation.CREATE,
                    columns=("id",),
                ),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.alternatives

    def test_sequence_change_is_a_migration_route(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                sequences=(SequenceChangeShape(TableObjectOperation.CREATE, name="ev_seq"),),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.alternatives

    def test_a_column_without_declarations_is_refused(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(ColumnChangeShape("code", TableObjectOperation.ALTER),),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives

    def test_a_missing_table_reference_is_refused(self, dialect):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=None,
                columns=(ColumnChangeShape("code", TableObjectOperation.DROP),),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives
        # The request contract rejects a bare string at construction, so this is
        # the defensive answer for the one Table-less request it will accept.
        assert answer.statements == ()


class TestContract:
    def test_a_satisfying_answer_never_claims_absorbed(self, dialect, table):
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape(
                        "code",
                        TableObjectOperation.CREATE,
                        new_declaration=_column(dialect),
                    ),
                ),
            )
        )
        assert answer.state is not SuggestionValueState.ABSORBED
        _assert_valued(answer)

    def test_every_refusal_reports_the_requested_properties_unhonoured(self, dialect, table):
        request = AlterTableRequest(
            table=table,
            indexes=(IndexChangeShape("idx_code", TableObjectOperation.CREATE),),
            requested=(AlterTableProperty.INDEXES, AlterTableProperty.TRANSACTIONAL),
        )
        answer = dialect.suggest_alter_table(request)
        _assert_refused(answer)
        assert answer.reports_cover(request.requested)
        assert all(report.honoured is False for report in answer.property_reports)
        assert all(report.reason for report in answer.property_reports)

    def test_every_satisfying_refusal_respects_the_payload_invariant(self, dialect, table):
        """A step without its own statement is never reported as a satisfying answer."""
        answer = dialect.suggest_alter_table(
            AlterTableRequest(
                table=table,
                columns=(
                    ColumnChangeShape("legacy", TableObjectOperation.DROP),
                    ColumnChangeShape(
                        "code",
                        TableObjectOperation.CREATE,
                        new_declaration=_column(dialect),
                    ),
                ),
                comments=(
                    CommentChangeShape(
                        CommentTarget.TABLE,
                        TableObjectOperation.ALTER,
                        new_text="events table",
                    ),
                ),
                rename="events_v2",
            )
        )
        _assert_valued(answer)
        assert answer.step_roles == (
            AlterStepRole.DROP_COLUMN,
            AlterStepRole.ADD_COLUMN,
            AlterStepRole.TABLE_OPTIONS,
            AlterStepRole.RENAME_TABLE,
        )
        assert len(answer.statements) == len(answer.steps)

    def test_the_module_adds_no_private_helper(self):
        """The suggestion module keeps construction inside ``suggest_alter_table``."""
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
        source = inspect.getsource(module.BigQueryAlterTableSuggestionMixin.suggest_alter_table)
        tree = ast.parse(textwrap.dedent(source))
        nested_defs = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name != "suggest_alter_table"
        ]
        assert module_functions == []
        assert class_helpers == []
        assert nested_defs == []
