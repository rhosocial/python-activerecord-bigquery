# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_merge_statement.py
"""Tests for BigQuery's MERGE formatter.

GoogleSQL branches: ``WHEN MATCHED [AND cond] THEN UPDATE SET | DELETE``,
``WHEN NOT MATCHED [BY TARGET] [AND cond] THEN INSERT [ROW]`` and ``WHEN NOT
MATCHED BY SOURCE [AND cond] THEN UPDATE SET | DELETE``. There is no DO
NOTHING. Pure construction -- no database. Each test constructs the MERGE node
and its actions at the use site.
"""

import pytest

from rhosocial.activerecord.backend.dialect import UnsupportedFeatureError
from rhosocial.activerecord.backend.expression import (
    Column,
    ComparisonPredicate,
    InsertStatement,
    MergeAction,
    MergeActionType,
    MergeStatement,
    OnConflictClause,
    Parameter,
    ValuesSource,
)
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.sources import NamedRelationRef
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.mixins.merge import BigQueryMergeMixin


@pytest.fixture
def dialect():
    return BigQueryDialect()


class TestBigQueryMergeCapabilities:
    def test_merge_parts(self, dialect):
        assert dialect.supports_merge() is True
        assert dialect.supports_merge_statement() is True
        assert dialect.supports_merge_do_nothing() is False
        assert dialect.supports_merge_when_not_matched_by_source() is True
        assert dialect.supports_on_conflict_clause() is False

    def test_formatter_resolves_to_the_bigquery_mixin(self, dialect):
        assert type(dialect).format_merge_statement == BigQueryMergeMixin.format_merge_statement


class TestBigQueryMergeRendering:
    def test_matched_update_with_condition(self, dialect):
        action = MergeAction(
            dialect,
            MergeActionType.UPDATE,
            assignments={"name": Column(dialect, "name", "src")},
        )
        action.condition = ComparisonPredicate(
            dialect, ">", Column(dialect, "qty", "src"), Parameter(dialect, 0)
        )
        sql, params = MergeStatement(
            dialect,
            target_table=Table(dialect, "tgt"),
            source=NamedRelationRef(dialect, Table(dialect, "src")),
            on_condition=ComparisonPredicate(
                dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
            ),
            when_matched=[action],
        ).to_sql()
        assert sql == (
            "MERGE INTO `tgt` USING `src` ON `tgt`.`id` = `src`.`id` "
            "WHEN MATCHED AND `src`.`qty` > ? THEN UPDATE SET `name` = `src`.`name`"
        )
        assert params == (0,)

    def test_matched_delete(self, dialect):
        sql, params = MergeStatement(
            dialect,
            target_table=Table(dialect, "tgt"),
            source=NamedRelationRef(dialect, Table(dialect, "src")),
            on_condition=ComparisonPredicate(
                dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
            ),
            when_matched=[MergeAction(dialect, MergeActionType.DELETE)],
        ).to_sql()
        assert sql == (
            "MERGE INTO `tgt` USING `src` ON `tgt`.`id` = `src`.`id` "
            "WHEN MATCHED THEN DELETE"
        )
        assert params == ()

    def test_not_matched_insert(self, dialect):
        action = MergeAction(
            dialect,
            MergeActionType.INSERT,
            assignments={
                "id": Column(dialect, "id", "src"),
                "name": Column(dialect, "name", "src"),
            },
        )
        sql, params = MergeStatement(
            dialect,
            target_table=Table(dialect, "tgt"),
            source=NamedRelationRef(dialect, Table(dialect, "src")),
            on_condition=ComparisonPredicate(
                dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
            ),
            when_not_matched=[action],
        ).to_sql()
        assert sql == (
            "MERGE INTO `tgt` USING `src` ON `tgt`.`id` = `src`.`id` "
            "WHEN NOT MATCHED BY TARGET THEN INSERT (`id`, `name`) "
            "VALUES (`src`.`id`, `src`.`name`)"
        )
        assert params == ()

    def test_not_matched_insert_row(self, dialect):
        sql, params = MergeStatement(
            dialect,
            target_table=Table(dialect, "tgt"),
            source=NamedRelationRef(dialect, Table(dialect, "src")),
            on_condition=ComparisonPredicate(
                dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
            ),
            when_not_matched=[MergeAction(dialect, MergeActionType.INSERT)],
        ).to_sql()
        assert sql == (
            "MERGE INTO `tgt` USING `src` ON `tgt`.`id` = `src`.`id` "
            "WHEN NOT MATCHED BY TARGET THEN INSERT ROW"
        )
        assert params == ()

    def test_not_matched_insert_with_condition(self, dialect):
        action = MergeAction(
            dialect,
            MergeActionType.INSERT,
            assignments={"id": Column(dialect, "id", "src")},
        )
        action.condition = ComparisonPredicate(
            dialect, ">", Column(dialect, "qty", "src"), Parameter(dialect, 0)
        )
        sql, params = MergeStatement(
            dialect,
            target_table=Table(dialect, "tgt"),
            source=NamedRelationRef(dialect, Table(dialect, "src")),
            on_condition=ComparisonPredicate(
                dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
            ),
            when_not_matched=[action],
        ).to_sql()
        assert sql == (
            "MERGE INTO `tgt` USING `src` ON `tgt`.`id` = `src`.`id` "
            "WHEN NOT MATCHED BY TARGET AND `src`.`qty` > ? "
            "THEN INSERT (`id`) VALUES (`src`.`id`)"
        )
        assert params == (0,)

    def test_by_source_update(self, dialect):
        sql, params = MergeStatement(
            dialect,
            target_table=Table(dialect, "tgt"),
            source=NamedRelationRef(dialect, Table(dialect, "src")),
            on_condition=ComparisonPredicate(
                dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
            ),
            when_not_matched_by_source=[
                MergeAction(
                    dialect,
                    MergeActionType.UPDATE,
                    assignments={"status": Column(dialect, "status", "src")},
                )
            ],
        ).to_sql()
        assert sql == (
            "MERGE INTO `tgt` USING `src` ON `tgt`.`id` = `src`.`id` "
            "WHEN NOT MATCHED BY SOURCE THEN UPDATE SET `status` = `src`.`status`"
        )
        assert params == ()

    def test_by_source_delete_with_condition(self, dialect):
        action = MergeAction(
            dialect,
            MergeActionType.DELETE,
            condition=ComparisonPredicate(
                dialect, "=", Column(dialect, "flag", "tgt"), Parameter(dialect, 1)
            ),
        )
        sql, params = MergeStatement(
            dialect,
            target_table=Table(dialect, "tgt"),
            source=NamedRelationRef(dialect, Table(dialect, "src")),
            on_condition=ComparisonPredicate(
                dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
            ),
            when_not_matched_by_source=[action],
        ).to_sql()
        assert sql == (
            "MERGE INTO `tgt` USING `src` ON `tgt`.`id` = `src`.`id` "
            "WHEN NOT MATCHED BY SOURCE AND `tgt`.`flag` = ? THEN DELETE"
        )
        assert params == (1,)


class TestBigQueryMergeRefusals:
    def test_do_nothing_is_refused(self, dialect):
        with pytest.raises(UnsupportedFeatureError, match="no DO NOTHING action"):
            MergeStatement(
                dialect,
                target_table=Table(dialect, "tgt"),
                source=NamedRelationRef(dialect, Table(dialect, "src")),
                on_condition=ComparisonPredicate(
                    dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
                ),
                when_matched=[MergeAction(dialect, MergeActionType.DO_NOTHING)],
            ).to_sql()

    def test_matched_insert_is_refused(self, dialect):
        with pytest.raises(UnsupportedFeatureError, match="WHEN MATCHED branch accepts only"):
            MergeStatement(
                dialect,
                target_table=Table(dialect, "tgt"),
                source=NamedRelationRef(dialect, Table(dialect, "src")),
                on_condition=ComparisonPredicate(
                    dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
                ),
                when_matched=[
                    MergeAction(
                        dialect,
                        MergeActionType.INSERT,
                        assignments={"id": Column(dialect, "id", "src")},
                    )
                ],
            ).to_sql()

    def test_not_matched_update_is_refused(self, dialect):
        with pytest.raises(UnsupportedFeatureError, match="WHEN NOT MATCHED branch accepts only"):
            MergeStatement(
                dialect,
                target_table=Table(dialect, "tgt"),
                source=NamedRelationRef(dialect, Table(dialect, "src")),
                on_condition=ComparisonPredicate(
                    dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
                ),
                when_not_matched=[
                    MergeAction(
                        dialect,
                        MergeActionType.UPDATE,
                        assignments={"name": Column(dialect, "name", "src")},
                    )
                ],
            ).to_sql()

    def test_not_matched_delete_is_refused(self, dialect):
        with pytest.raises(UnsupportedFeatureError, match="WHEN NOT MATCHED branch accepts only"):
            MergeStatement(
                dialect,
                target_table=Table(dialect, "tgt"),
                source=NamedRelationRef(dialect, Table(dialect, "src")),
                on_condition=ComparisonPredicate(
                    dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
                ),
                when_not_matched=[MergeAction(dialect, MergeActionType.DELETE)],
            ).to_sql()

    def test_by_source_insert_is_refused(self, dialect):
        with pytest.raises(
            UnsupportedFeatureError, match="WHEN NOT MATCHED BY SOURCE branch accepts only"
        ):
            MergeStatement(
                dialect,
                target_table=Table(dialect, "tgt"),
                source=NamedRelationRef(dialect, Table(dialect, "src")),
                on_condition=ComparisonPredicate(
                    dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
                ),
                when_not_matched_by_source=[
                    MergeAction(
                        dialect,
                        MergeActionType.INSERT,
                        assignments={"id": Column(dialect, "id", "src")},
                    )
                ],
            ).to_sql()

    def test_a_merge_needs_at_least_one_branch(self, dialect):
        with pytest.raises(ValueError, match="at least one WHEN clause"):
            MergeStatement(
                dialect,
                target_table=Table(dialect, "tgt"),
                source=NamedRelationRef(dialect, Table(dialect, "src")),
                on_condition=ComparisonPredicate(
                    dialect, "=", Column(dialect, "id", "tgt"), Column(dialect, "id", "src")
                ),
            ).to_sql()

    def test_on_conflict_clause_is_refused(self, dialect):
        source = ValuesSource(dialect, values_list=[[Parameter(dialect, 1)]])
        expr = InsertStatement(
            dialect,
            into=Table(dialect, "users"),
            source=source,
            on_conflict=OnConflictClause(dialect, ["id"], do_nothing=True),
        )
        with pytest.raises(UnsupportedFeatureError, match="does not support ON CONFLICT"):
            expr.to_sql()
