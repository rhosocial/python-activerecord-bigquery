# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/alter_table_suggestion.py
"""BigQuery's ALTER TABLE plan.

BigQuery can add, drop and rename a column, set table options (including the
table description), and rename the table.  It has no plain ``CREATE INDEX``,
no enforced table constraints, no sequence objects and no multi-statement
transaction; those changes are refused with the routes it leaves instead.
A partition-scheme change is a rebuild, because BigQuery has no in-place
partitioning change.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ....expression.objects import Table
from ....suggestion import (
    AlterStep,
    AlterStepRole,
    AlterTableSuggestion,
    ChangePointFallback,
    CommentTarget,
    DataMovePlan,
    DataMoveRole,
    DataMoveStep,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableObjectOperation,
    TableRebuildPlan,
    chain_advisories,
    dialect_transactional_ddl,
    failure_policy,
    suggestion_property_reports,
)
from ..expression.statements.table_options import BigQueryAlterTableSetOptionsStatement

if TYPE_CHECKING:  # pragma: no cover
    from ....suggestion import AlterTableRequest

__all__ = ["BigQueryAlterTableSuggestionMixin"]


class BigQueryAlterTableSuggestionMixin:
    """Answer BigQuery's in-place ALTER chain, or the route it needs instead."""

    def suggest_alter_table(self, request: "AlterTableRequest") -> AlterTableSuggestion:
        if not isinstance(request.table, Table):
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                reason="ALTER TABLE needs an expression Table reference",
            )
        if request.indexes:
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.MIGRATION,),
                reason="BigQuery has no plain CREATE/DROP INDEX",
            )
        if request.constraints or request.primary_key is not None:
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.MIGRATION,),
                reason="BigQuery table constraints have no modelled ALTER expression",
            )
        if request.sequences:
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.MIGRATION,),
                reason="BigQuery has no sequence objects",
            )
        if request.partition is not None:
            rebuild = TableRebuildPlan(
                steps=(AlterStep(AlterStepRole.REBUILD, target=request.table.name),),
                source=request.table.name,
                target=request.table.name,
                data_copy=True,
                data=DataMovePlan(
                    steps=(DataMoveStep(DataMoveRole.COPY, target=request.table.name),),
                    reason="the new partition scheme needs a recreated table",
                ),
                reason="BigQuery has no in-place partition-scheme change",
            )
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.REBUILD,),
                reason="BigQuery has no in-place partition-scheme change",
                rebuild=rebuild,
                requires_data=True,
            )

        from ....expression.statements import (
            AddColumnAction,
            AlterTableStatement,
            DropColumnAction,
            RenameColumnAction,
            RenameTableAction,
        )

        table = request.table
        drops = []
        changes = []
        additions = []
        options = []
        rename = []

        for column in request.columns:
            if column.operation is TableObjectOperation.DROP:
                drops.append(
                    AlterStep(
                        AlterStepRole.DROP_COLUMN,
                        AlterTableStatement(self, table, DropColumnAction(self, column.name)),
                        target=column.name,
                    )
                )
            elif column.operation is TableObjectOperation.RENAME:
                statement = None
                if self.supports_rename_column():
                    statement = AlterTableStatement(
                        self,
                        table,
                        RenameColumnAction(
                            self,
                            old_name=column.name,
                            new_name=column.new_name,
                        ),
                    )
                changes.append(
                    AlterStep(AlterStepRole.RENAME_COLUMN, statement, target=column.new_name)
                )
            elif column.operation is TableObjectOperation.CREATE:
                statement = None
                if column.new_declaration is not None:
                    statement = AlterTableStatement(
                        self,
                        table,
                        AddColumnAction(self, column.new_declaration),
                    )
                additions.append(AlterStep(AlterStepRole.ADD_COLUMN, statement, target=column.name))
            elif column.operation is TableObjectOperation.REORDER:
                changes.append(AlterStep(AlterStepRole.REORDER_COLUMN, target=column.name))
            else:
                changes.append(AlterStep(AlterStepRole.MODIFY_COLUMN, target=column.name))

        for comment in request.comments or ():
            if comment.target is CommentTarget.COLUMN:
                return AlterTableSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    alternatives=(ChangePointFallback.MIGRATION,),
                    reason="BigQuery column descriptions have no modelled ALTER expression",
                )
        table_comment = self._table_comment(request.comments)
        if table_comment is not None:
            text = None if table_comment.clear else table_comment.new_text
            options.append(
                AlterStep(
                    AlterStepRole.TABLE_OPTIONS,
                    BigQueryAlterTableSetOptionsStatement(self, table, (("description", text),)),
                    target="table_options",
                )
            )
        elif request.table_options is not None:
            new = request.table_options.new
            if not isinstance(new, tuple) or not new:
                return AlterTableSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                    reason="the new BigQuery table options were not supplied as option pairs",
                )
            options.append(
                AlterStep(
                    AlterStepRole.TABLE_OPTIONS,
                    BigQueryAlterTableSetOptionsStatement(self, table, new),
                    target="table_options",
                )
            )

        if request.rename:
            rename.append(
                AlterStep(
                    AlterStepRole.RENAME_TABLE,
                    AlterTableStatement(
                        self,
                        table,
                        RenameTableAction(self, table.name, request.rename),
                    ),
                    target=request.rename,
                )
            )

        steps = tuple(drops + changes + additions + options + rename)
        requires_data = any(
            column.needs_backfill or column.data_change for column in request.columns
        )
        transactional = dialect_transactional_ddl(self)
        honoured = tuple(item.value for item in request.requested)
        return AlterTableSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.ABSORBED,
            steps=steps,
            ordered=True,
            failure_policy=failure_policy(transactional, len(steps) or 1),
            advisories=chain_advisories(transactional, len(steps) or 1),
            property_reports=suggestion_property_reports(honoured, honoured),
            requires_data=requires_data,
        )

    @staticmethod
    def _table_comment(comments):
        for comment in comments or ():
            if comment.target is CommentTarget.TABLE:
                return comment
        return None
