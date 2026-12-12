# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_table_reshape_suggestion.py
"""BigQuery's reshape, swap and copy answers, rendered offline.

The dialect is constructed directly and no connection is opened.  Every
satisfying answer is pinned by exact SQL and by the invariant that each
reported step owns a statement; every refusal is pinned as ``ABSENT``, empty,
with a reason and at least one alternative.
"""

import ast
import inspect
import textwrap

import pytest
from rhosocial.activerecord.backend.expression.objects import Table, View
from rhosocial.activerecord.backend.expression.statements import (
    ColumnConstraint,
    ColumnDefinition,
    ColumnNullableConstraint,
    ColumnPrimaryKeyConstraint,
    ColumnUniqueConstraint,
    CreateTableOptions,
    IdentityClause,
    IndexDefinition,
    TableConstraint,
    TableForeignKeyConstraint,
)
from rhosocial.activerecord.backend.expression.types import IntegerType, TextType
from rhosocial.activerecord.backend.suggestion import (
    ChangePointFallback,
    DataCopyRequest,
    DataCopyRoute,
    DataCopySuggestionSupport,
    DependentsPolicy,
    IdentityPolicy,
    ReshapeMode,
    ReshapeProperty,
    ReshapeRoute,
    ReshapeStrategy,
    SuggestionAnswerStatus,
    SuggestionValueState,
    SwapStrategy,
    TableReshapeRequest,
    TableReshapeSuggestionSupport,
    TableSwapRequest,
    TableSwapSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.expression import (
    BigQueryCreateTableStatement,
    BigQueryTablePartitionByClause,
)
from rhosocial.activerecord.backend.impl.bigquery.suggestion import (
    table_reshape_suggestion as module,
)

PROTOCOL_METHODS = (
    (TableReshapeSuggestionSupport, "suggest_table_reshape"),
    (TableSwapSuggestionSupport, "suggest_table_swap"),
    (DataCopySuggestionSupport, "suggest_data_copy"),
)


@pytest.fixture
def dialect():
    return BigQueryDialect()


def _pk(dialect, *, not_enforced=True):
    return ColumnConstraint(
        dialect,
        branch=ColumnPrimaryKeyConstraint(dialect),
        not_enforced=not_enforced,
    )


def _declaration(
    dialect,
    name,
    *,
    partition_by=None,
    indexes=(),
    temporary=False,
    pk=True,
    pk_not_enforced=True,
    extra_columns=(),
    table_constraints=(),
    table_options=None,
    if_not_exists=False,
):
    columns = [ColumnDefinition(dialect, "id", IntegerType(dialect))]
    if pk:
        columns[0].constraints.append(_pk(dialect, not_enforced=pk_not_enforced))
    columns.extend(extra_columns)
    columns.append(ColumnDefinition(dialect, "code", TextType(dialect)))
    return BigQueryCreateTableStatement(
        dialect,
        Table(dialect, name),
        columns,
        indexes=list(indexes),
        table_constraints=list(table_constraints),
        temporary=temporary,
        if_not_exists=if_not_exists,
        table_options=table_options,
        partition_by=partition_by,
    )


def _reshape(dialect, mode=ReshapeMode.RESHAPE):
    source = Table(dialect, "t")
    if mode is ReshapeMode.SPLIT:
        targets = (Table(dialect, "ta"), Table(dialect, "tb"))
        declarations = (
            _declaration(dialect, "ta__staging"),
            _declaration(dialect, "tb__staging"),
        )
        return TableReshapeRequest(
            mode,
            (source,),
            targets,
            target_declarations=declarations,
            staging_names=("ta__staging", "tb__staging"),
            backup_names=("t__backup",),
            split_rules=("left", "right"),
        )
    if mode is ReshapeMode.MERGE:
        sources = (Table(dialect, "ta"), Table(dialect, "tb"))
        target = Table(dialect, "t")
        return TableReshapeRequest(
            mode,
            sources,
            (target,),
            target_declarations=(_declaration(dialect, "t__staging"),),
            staging_names=("t__staging",),
            backup_names=("ta__backup", "tb__backup"),
            merge_rules=("a", "b"),
        )
    return TableReshapeRequest(
        mode,
        (source,),
        (Table(dialect, "t"),),
        target_declarations=(_declaration(dialect, "t__staging"),),
        staging_names=("t__staging",),
        backup_names=("t__backup",),
    )


def _sql(statements):
    return [statement.to_sql()[0] for statement in statements]


def _assert_valued(answer):
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.VALUED
    assert answer.is_actionable


def _assert_reshape_valued(answer):
    _assert_valued(answer)
    assert answer.steps
    assert answer.statements
    payload = tuple(step.statement for step in answer.steps if step.statement is not None)
    assert len(payload) == len(answer.steps)
    assert answer.statements == payload


def _assert_refused(answer):
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.state is SuggestionValueState.ABSENT
    assert getattr(answer, "statements", ()) == ()
    assert getattr(answer, "copy_statements", ()) == ()
    assert answer.alternatives
    assert answer.reason
    assert not answer.is_actionable


def _assert_reshape_refused(answer):
    _assert_refused(answer)
    assert answer.native is None
    assert answer.swaps == ()
    assert answer.copies == ()
    assert answer.steps == ()
    assert answer.statements == ()


class TestProtocolRegistration:
    @pytest.mark.parametrize("protocol,method", PROTOCOL_METHODS)
    def test_dialect_advertises_every_protocol(self, dialect, protocol, method):
        assert isinstance(dialect, protocol)
        assert callable(getattr(dialect, method))

    @pytest.mark.parametrize("protocol,method", PROTOCOL_METHODS)
    def test_answers_are_declared_in_this_backend(self, dialect, protocol, method):
        owner = getattr(type(dialect), method)
        assert owner.__module__ == module.__name__

    def test_rename_is_declared_as_a_capability(self, dialect):
        assert dialect.supports_rename_table() is True


class TestSwap:
    def test_a_new_name_is_one_atomic_rename(self, dialect):
        answer = dialect.suggest_table_swap(
            TableSwapRequest(staging_name="branch__staging", final_name="branch")
        )
        _assert_valued(answer)
        assert answer.strategy is SwapStrategy.ATOMIC_MULTI_RENAME
        assert answer.atomic is True
        assert answer.window == "0"
        assert _sql(answer.statements) == ["ALTER TABLE `branch__staging` RENAME TO `branch`"]
        assert _sql(answer.rollback_statements) == [
            "ALTER TABLE `branch` RENAME TO `branch__staging`"
        ]

    def test_replace_reports_a_sequential_window(self, dialect):
        answer = dialect.suggest_table_swap(
            TableSwapRequest(
                staging_name="t__staging",
                table=Table(dialect, "t"),
                backup_name="t__backup",
            )
        )
        _assert_valued(answer)
        assert answer.strategy is SwapStrategy.SEQUENTIAL_WINDOW
        assert answer.atomic is False
        assert answer.window
        assert "absent" in answer.window
        assert _sql(answer.statements) == [
            "ALTER TABLE `t` RENAME TO `t__backup`",
            "ALTER TABLE `t__staging` RENAME TO `t`",
        ]
        assert _sql(answer.rollback_statements) == [
            "ALTER TABLE `t` RENAME TO `t__staging`",
            "ALTER TABLE `t__backup` RENAME TO `t`",
        ]

    def test_replace_keeps_the_dataset_of_the_old_table(self, dialect):
        answer = dialect.suggest_table_swap(
            TableSwapRequest(
                staging_name="t__staging",
                table=Table(dialect, "t", schema_name="app"),
                backup_name="t__backup",
            )
        )
        _assert_valued(answer)
        assert _sql(answer.statements) == [
            "ALTER TABLE `app`.`t` RENAME TO `t__backup`",
            "ALTER TABLE `app`.`t__staging` RENAME TO `t`",
        ]

    def test_qualified_destination_is_refused(self, dialect):
        answer = dialect.suggest_table_swap(
            TableSwapRequest(staging_name="s", final_name="other.branch")
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_FIELD in answer.alternatives
        assert "same dataset" in answer.reason

    def test_identical_names_are_refused(self, dialect):
        answer = dialect.suggest_table_swap(
            TableSwapRequest(staging_name="same", final_name="same")
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_FIELD in answer.alternatives

    def test_colliding_backup_is_refused(self, dialect):
        answer = dialect.suggest_table_swap(
            TableSwapRequest(
                staging_name="t__staging",
                table=Table(dialect, "t"),
                backup_name="t__staging",
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_FIELD in answer.alternatives

    def test_a_missing_rename_capability_is_refused(self, dialect, monkeypatch):
        monkeypatch.setattr(dialect, "supports_rename_table", lambda: False)
        answer = dialect.suggest_table_swap(TableSwapRequest(staging_name="s", final_name="t2"))
        _assert_refused(answer)
        assert answer.strategy is SwapStrategy.UNSUPPORTED
        assert ChangePointFallback.MIGRATION in answer.alternatives

    def test_a_non_table_source_is_refused(self, dialect):
        answer = dialect.suggest_table_swap(
            TableSwapRequest(
                staging_name="s",
                table=View(dialect, "v"),
                backup_name="b",
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives


class TestCopy:
    def test_insert_select_names_its_chunk_key(self, dialect):
        answer = dialect.suggest_data_copy(
            DataCopyRequest(
                source=Table(dialect, "t"),
                target=Table(dialect, "t__staging"),
                columns=(("id", "id"), ("code", "code")),
                chunk_key=("id",),
                batch_size=250,
                preserve_identity=True,
            )
        )
        _assert_valued(answer)
        assert answer.route is DataCopyRoute.INSERT_SELECT
        assert answer.chunk_key == ("id",)
        assert answer.batch_limit == 250
        assert answer.identity_policy is IdentityPolicy.PRESERVE
        assert answer.requires_quiesce is True
        assert answer.requires_data is True

    def test_identity_is_reset_when_preservation_was_not_requested(self, dialect):
        answer = dialect.suggest_data_copy(
            DataCopyRequest(
                source=Table(dialect, "t"),
                target=Table(dialect, "t__staging"),
                chunk_key=("id",),
            )
        )
        _assert_valued(answer)
        assert answer.identity_policy is IdentityPolicy.RESET

    def test_online_copy_is_refused(self, dialect):
        answer = dialect.suggest_data_copy(
            DataCopyRequest(
                source=Table(dialect, "t"),
                target=Table(dialect, "t__staging"),
                chunk_key=("id",),
                online=True,
            )
        )
        _assert_refused(answer)
        assert answer.route is DataCopyRoute.UNSUPPORTED
        assert ChangePointFallback.AUTHORISED_PLAN in answer.alternatives

    def test_a_partition_target_is_refused(self, dialect):
        answer = dialect.suggest_data_copy(
            DataCopyRequest(
                source=Table(dialect, "t"),
                target=Table(dialect, "t__staging"),
                chunk_key=("id",),
                target_partition=object(),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.REBUILD in answer.alternatives

    def test_a_missing_chunk_key_is_refused(self, dialect):
        answer = dialect.suggest_data_copy(
            DataCopyRequest(
                source=Table(dialect, "t"),
                target=Table(dialect, "t__staging"),
            )
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_FIELD in answer.alternatives

    def test_a_non_table_reference_is_refused(self, dialect):
        answer = dialect.suggest_data_copy(
            DataCopyRequest(source="t", target=Table(dialect, "t__staging"), chunk_key=("id",))
        )
        _assert_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives


class TestReshape:
    def test_replace_creates_copies_and_swaps_with_the_window(self, dialect):
        answer = dialect.suggest_table_reshape(_reshape(dialect))
        _assert_reshape_valued(answer)
        assert answer.route is ReshapeRoute.SHADOW
        assert answer.mode is ReshapeMode.RESHAPE
        assert len(answer.swaps) == 1
        assert len(answer.copies) == 1
        assert answer.swaps[0].strategy is SwapStrategy.SEQUENTIAL_WINDOW
        assert answer.swaps[0].atomic is False
        assert answer.window == answer.swaps[0].window
        assert answer.requires_quiesce is True
        assert answer.requires_data is True
        assert _sql(answer.statements) == [
            "CREATE TABLE `t__staging` (`id` INT64 PRIMARY KEY NOT ENFORCED, `code` STRING)",
            "ALTER TABLE `t` RENAME TO `t__backup`",
            "ALTER TABLE `t__staging` RENAME TO `t`",
        ]
        assert _sql(answer.rollback_statements) == [
            "ALTER TABLE `t` RENAME TO `t__staging`",
            "ALTER TABLE `t__backup` RENAME TO `t`",
        ]

    def test_a_new_target_name_needs_no_backup(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t_v2"),),
                target_declarations=(_declaration(dialect, "t_v2__staging"),),
                staging_names=("t_v2__staging",),
            )
        )
        _assert_reshape_valued(answer)
        assert len(answer.swaps) == 1
        assert answer.swaps[0].strategy is SwapStrategy.ATOMIC_MULTI_RENAME
        assert answer.window == "0"
        assert _sql(answer.statements) == [
            "CREATE TABLE `t_v2__staging` (`id` INT64 PRIMARY KEY NOT ENFORCED, `code` STRING)",
            "ALTER TABLE `t_v2__staging` RENAME TO `t_v2`",
        ]

    def test_split_has_one_swap_and_copy_per_target(self, dialect):
        answer = dialect.suggest_table_reshape(_reshape(dialect, ReshapeMode.SPLIT))
        _assert_reshape_valued(answer)
        assert answer.route is ReshapeRoute.SPLIT_MERGE
        assert len(answer.swaps) == 2
        assert len(answer.copies) == 2
        assert _sql(answer.statements)[-3:] == [
            "ALTER TABLE `t` RENAME TO `t__backup`",
            "ALTER TABLE `ta__staging` RENAME TO `ta`",
            "ALTER TABLE `tb__staging` RENAME TO `tb`",
        ]
        assert [swap.strategy for swap in answer.swaps] == [
            SwapStrategy.SEQUENTIAL_WINDOW,
            SwapStrategy.ATOMIC_MULTI_RENAME,
        ]

    def test_merge_has_one_copy_per_source_and_one_swap(self, dialect):
        answer = dialect.suggest_table_reshape(_reshape(dialect, ReshapeMode.MERGE))
        _assert_reshape_valued(answer)
        assert answer.route is ReshapeRoute.SPLIT_MERGE
        assert len(answer.swaps) == 1
        assert len(answer.copies) == 2
        assert _sql(answer.statements)[-3:] == [
            "ALTER TABLE `ta` RENAME TO `ta__backup`",
            "ALTER TABLE `tb` RENAME TO `tb__backup`",
            "ALTER TABLE `t__staging` RENAME TO `t`",
        ]
        assert _sql(answer.rollback_statements) == [
            "ALTER TABLE `t` RENAME TO `t__staging`",
            "ALTER TABLE `tb__backup` RENAME TO `tb`",
            "ALTER TABLE `ta__backup` RENAME TO `ta`",
        ]

    def test_partitioned_declaration_is_carried_to_the_staging_create(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(
                    _declaration(
                        dialect,
                        "t__staging",
                        partition_by=BigQueryTablePartitionByClause(
                            dialect, "DATE(created_at)", ["id"]
                        ),
                    ),
                ),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_valued(answer)
        assert "PARTITION BY DATE(created_at)" in _sql(answer.statements)[0]
        assert "CLUSTER BY id" in _sql(answer.statements)[0]

    def test_staging_create_strips_or_replace_and_if_not_exists(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(
                    _declaration(
                        dialect,
                        "t__staging",
                        table_options=CreateTableOptions(dialect, or_replace=True),
                        if_not_exists=True,
                    ),
                ),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_valued(answer)
        create_sql = _sql(answer.statements)[0]
        assert create_sql.startswith("CREATE TABLE")
        assert "OR REPLACE" not in create_sql
        assert "IF NOT EXISTS" not in create_sql

    def test_a_foreign_key_without_not_enforced_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(
                    _declaration(
                        dialect,
                        "t__staging",
                        table_constraints=(
                            TableConstraint(
                                dialect,
                                branch=TableForeignKeyConstraint(
                                    dialect,
                                    ["id"],
                                    (Table(dialect, "parent"), ["id"]),
                                ),
                            ),
                        ),
                    ),
                ),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert "NOT ENFORCED" in answer.reason

    def test_every_valued_step_carries_its_statement(self, dialect):
        for mode in (ReshapeMode.RESHAPE, ReshapeMode.SPLIT, ReshapeMode.MERGE):
            answer = dialect.suggest_table_reshape(_reshape(dialect, mode))
            _assert_reshape_valued(answer)
            assert all(swap.is_actionable for swap in answer.swaps)
            assert all(copy.is_actionable for copy in answer.copies)
            assert answer.statements == tuple(step.statement for step in answer.steps)

    def test_native_route_is_refused_with_the_rebuild_alternative(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                strategy=ReshapeStrategy.NATIVE,
            )
        )
        _assert_reshape_refused(answer)
        assert answer.route is ReshapeRoute.NATIVE
        assert ChangePointFallback.REBUILD in answer.alternatives
        assert "in-place" in answer.reason

    def test_online_reshape_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                online=True,
            )
        )
        _assert_reshape_refused(answer)
        assert ChangePointFallback.AUTHORISED_PLAN in answer.alternatives

    def test_named_dependents_block_the_reshape(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(_declaration(dialect, "t__staging"),),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
                dependents=("view v_t",),
            )
        )
        _assert_reshape_refused(answer)
        assert answer.dependents_policy is DependentsPolicy.BLOCK
        assert ChangePointFallback.SEPARATE_STATEMENT in answer.alternatives

    def test_a_target_partition_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_partition=object(),
            )
        )
        _assert_reshape_refused(answer)
        assert ChangePointFallback.REBUILD in answer.alternatives

    def test_a_missing_declaration_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives

    def test_a_non_create_declaration_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(object(),),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives

    def test_a_missing_staging_name_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(_declaration(dialect, "t__staging"),),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert ChangePointFallback.SUPPLY_FIELD in answer.alternatives

    def test_a_missing_backup_for_a_replace_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(_declaration(dialect, "t__staging"),),
                staging_names=("t__staging",),
            )
        )
        _assert_reshape_refused(answer)
        assert ChangePointFallback.SUPPLY_FIELD in answer.alternatives

    def test_a_split_without_rules_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.SPLIT,
                (Table(dialect, "t"),),
                (Table(dialect, "ta"), Table(dialect, "tb")),
                target_declarations=(
                    _declaration(dialect, "ta__staging"),
                    _declaration(dialect, "tb__staging"),
                ),
                staging_names=("ta__staging", "tb__staging"),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives

    def test_a_merge_without_rules_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.MERGE,
                (Table(dialect, "ta"), Table(dialect, "tb")),
                (Table(dialect, "t"),),
                target_declarations=(_declaration(dialect, "t__staging"),),
                staging_names=("t__staging",),
                backup_names=("ta__backup", "tb__backup"),
            )
        )
        _assert_reshape_refused(answer)
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives

    def test_a_missing_chunk_key_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(_declaration(dialect, "t__staging", pk=False),),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert "chunk key" in answer.reason
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives

    def test_colliding_names_are_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.SPLIT,
                (Table(dialect, "t"),),
                (Table(dialect, "ta"), Table(dialect, "tb")),
                target_declarations=(
                    _declaration(dialect, "ta__staging"),
                    _declaration(dialect, "tb__staging"),
                ),
                staging_names=("ta", "tb__staging"),
                backup_names=("t__backup",),
                split_rules=("left", "right"),
            )
        )
        _assert_reshape_refused(answer)
        assert "staging name collides" in answer.reason

    def test_an_inline_index_is_refused_as_a_separate_object(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(
                    _declaration(
                        dialect,
                        "t__staging",
                        indexes=(IndexDefinition(dialect, "idx_code", ["code"]),),
                    ),
                ),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert "SEARCH INDEX" in answer.reason
        assert ChangePointFallback.SEPARATE_STATEMENT in answer.alternatives

    def test_a_temporary_declaration_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(_declaration(dialect, "t__staging", temporary=True),),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert "temporary" in answer.reason

    def test_a_primary_key_without_not_enforced_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(_declaration(dialect, "t__staging", pk_not_enforced=False),),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert "NOT ENFORCED" in answer.reason

    def test_a_unique_constraint_is_refused_by_the_render_check(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(
                    _declaration(
                        dialect,
                        "t__staging",
                        extra_columns=(
                            ColumnDefinition(
                                dialect,
                                "email",
                                TextType(dialect),
                                constraints=[
                                    ColumnConstraint(
                                        dialect,
                                        branch=ColumnUniqueConstraint(dialect),
                                    )
                                ],
                            ),
                        ),
                    ),
                ),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert "not renderable" in answer.reason
        assert ChangePointFallback.SUPPLY_DECLARATION in answer.alternatives

    def test_an_explicit_null_modifier_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(
                    _declaration(
                        dialect,
                        "t__staging",
                        extra_columns=(
                            ColumnDefinition(
                                dialect,
                                "note",
                                TextType(dialect),
                                constraints=[
                                    ColumnConstraint(
                                        dialect,
                                        branch=ColumnNullableConstraint(dialect),
                                    )
                                ],
                            ),
                        ),
                    ),
                ),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert "NULL" in answer.reason

    def test_a_generated_always_identity_column_is_refused(self, dialect):
        answer = dialect.suggest_table_reshape(
            TableReshapeRequest(
                ReshapeMode.RESHAPE,
                (Table(dialect, "t"),),
                (Table(dialect, "t"),),
                target_declarations=(
                    _declaration(
                        dialect,
                        "t__staging",
                        extra_columns=(
                            ColumnDefinition(
                                dialect,
                                "seq",
                                IntegerType(dialect),
                                attributes=[IdentityClause(dialect, "ALWAYS")],
                            ),
                        ),
                    ),
                ),
                staging_names=("t__staging",),
                backup_names=("t__backup",),
            )
        )
        _assert_reshape_refused(answer)
        assert "identity" in answer.reason

    def test_the_reshape_requires_a_rename_capability(self, dialect, monkeypatch):
        monkeypatch.setattr(dialect, "supports_rename_table", lambda: False)
        answer = dialect.suggest_table_reshape(_reshape(dialect))
        _assert_reshape_refused(answer)
        assert ChangePointFallback.MIGRATION in answer.alternatives

    def test_a_valued_answer_reports_the_requested_properties(self, dialect):
        request = TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (Table(dialect, "t"),),
            (Table(dialect, "t"),),
            target_declarations=(_declaration(dialect, "t__staging"),),
            staging_names=("t__staging",),
            backup_names=("t__backup",),
            requested=(
                ReshapeProperty.ROUTE,
                ReshapeProperty.SWAP,
                ReshapeProperty.COPY,
                ReshapeProperty.NATIVE,
                ReshapeProperty.DEPENDENTS,
            ),
        )
        answer = dialect.suggest_table_reshape(request)
        assert answer.reports_cover(request.requested)
        honoured = {report.name for report in answer.property_reports if report.honoured}
        assert {"route", "swap", "copy"} <= honoured
        assert "native" not in honoured
        assert "dependents" not in honoured
        assert all(report.reason for report in answer.property_reports if not report.honoured)

    def test_a_refusal_reports_every_requested_property_unhonoured(self, dialect):
        request = TableReshapeRequest(
            ReshapeMode.RESHAPE,
            (Table(dialect, "t"),),
            (Table(dialect, "t"),),
            strategy=ReshapeStrategy.NATIVE,
            requested=(ReshapeProperty.ROUTE, ReshapeProperty.NATIVE),
        )
        answer = dialect.suggest_table_reshape(request)
        _assert_reshape_refused(answer)
        assert answer.reports_cover(request.requested)
        assert all(report.honoured is False for report in answer.property_reports)
        assert all(report.reason for report in answer.property_reports)


class TestContract:
    def test_the_module_adds_no_private_helper(self):
        module_functions = [
            name
            for name, value in vars(module).items()
            if inspect.isfunction(value)
            and value.__module__ == module.__name__
            and name.startswith("_")
        ]
        class_helpers = [
            name
            for name in vars(module.BigQueryTableReshapeSuggestionMixin)
            if name.startswith("_") and not name.startswith("__")
        ]
        method_sources = (
            module.BigQueryTableReshapeSuggestionMixin.suggest_table_reshape,
            module.BigQueryTableReshapeSuggestionMixin.suggest_table_swap,
            module.BigQueryTableReshapeSuggestionMixin.suggest_data_copy,
        )
        nested_defs = []
        for method in method_sources:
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
