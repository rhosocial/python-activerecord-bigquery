# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/alter_table_suggestion.py
"""BigQuery's ALTER TABLE plan.

GoogleSQL can add, drop and rename a column, set or drop a column default,
set or drop ``NOT NULL``, add and drop a *foreign-key* constraint, set table
options (including the table description) and rename the table.  A satisfying
answer carries one :class:`~...expression.statements.AlterTableStatement` (or
one ``SET OPTIONS`` statement) per reported step, so the chain is executable
without a later party materialising it.

What BigQuery cannot express is refused with the route it leaves instead:

* a column **type** change -- GoogleSQL has no in-place ``SET DATA TYPE``; the
  table is recreated and its rows copied;
* a column **reorder** -- there is no ``FIRST`` / ``AFTER`` position marker;
* a **partition-scheme** change -- partitioning is fixed at creation, so the
  change is a rebuild under an explicitly authorised plan;
* an **index** change -- BigQuery has SEARCH INDEX / AI INDEX objects, created
  and dropped by their own statements.  No index statement class exists in this
  backend, so no ``ALTER TABLE ... INDEX`` (and no placeholder step) is emitted;
* a **column description** change -- the documented spelling is
  ``ALTER COLUMN ... SET OPTIONS(description = ...)``, which has no modelled
  statement class here; the table description *is* expressible through
  ``SET OPTIONS(description = ...)``;
* a **primary-key** change, a sequence change, a constraint ``RENAME`` and the
  constraint kinds ``ADD`` cannot add (only a ``NOT ENFORCED`` foreign key is
  addable, and only a named foreign key is droppable).

The final payload check guarantees the invariant this layer promises: every
reported step carries its own statement, and the suggestion is ``VALUED`` only
when that chain is complete.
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
    ConstraintKind,
    SuggestionAnswerStatus,
    SuggestionValueState,
    TableObjectOperation,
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

        from ....expression.statements import (
            AddColumnAction,
            AddTableConstraintAction,
            AlterColumnAction,
            AlterTableStatement,
            ColumnAlterOperation,
            ColumnDefaultConstraint,
            ColumnDefinition,
            ColumnNotNullConstraint,
            CreateTableOptions,
            DropColumnAction,
            DropTableConstraintAction,
            RenameColumnAction,
            RenameTableAction,
            TableCommentClause,
            TableConstraint,
            TableForeignKeyConstraint,
        )

        table = request.table
        refusal_reasons = []
        refusal_alternatives = []

        drop_constraints = []
        drop_columns = []
        modify_columns = []
        rename_columns = []
        add_columns = []
        add_constraints = []
        table_option_steps = []
        rename_table = []

        requires_data = any(
            column.needs_backfill or column.data_change for column in request.columns
        )

        if request.indexes:
            refusal_reasons.append(
                "BigQuery indexes are SEARCH INDEX / AI INDEX objects, created and "
                "dropped by CREATE SEARCH INDEX ... ON <table> / DROP SEARCH INDEX "
                "... ON <table>; this backend models no index statement class and "
                "emits no ALTER TABLE ... INDEX"
            )
            if ChangePointFallback.SEPARATE_STATEMENT not in refusal_alternatives:
                refusal_alternatives.append(ChangePointFallback.SEPARATE_STATEMENT)

        if request.primary_key is not None:
            refusal_reasons.append(
                "BigQuery cannot add or drop a primary key after the table is created"
            )
            if ChangePointFallback.MIGRATION not in refusal_alternatives:
                refusal_alternatives.append(ChangePointFallback.MIGRATION)

        if request.sequences:
            refusal_reasons.append("BigQuery has no sequence objects")
            if ChangePointFallback.MIGRATION not in refusal_alternatives:
                refusal_alternatives.append(ChangePointFallback.MIGRATION)

        if request.partition is not None:
            refusal_reasons.append(
                "BigQuery has no in-place partition-scheme change; recreate the table "
                "with the target partitioning and copy its rows under an explicitly "
                "authorised plan"
            )
            if ChangePointFallback.REBUILD not in refusal_alternatives:
                refusal_alternatives.append(ChangePointFallback.REBUILD)
            if ChangePointFallback.AUTHORISED_PLAN not in refusal_alternatives:
                refusal_alternatives.append(ChangePointFallback.AUTHORISED_PLAN)
            requires_data = True

        for column in request.columns:
            if column.operation is TableObjectOperation.DROP:
                if not self.supports_drop_column():
                    refusal_reasons.append(f"BigQuery cannot drop column {column.name!r} in place")
                    if ChangePointFallback.MIGRATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.MIGRATION)
                    continue
                drop_columns.append(
                    AlterStep(
                        AlterStepRole.DROP_COLUMN,
                        AlterTableStatement(self, table, DropColumnAction(self, column.name)),
                        target=column.name,
                    )
                )
            elif column.operation is TableObjectOperation.RENAME:
                if not self.supports_rename_column():
                    refusal_reasons.append(
                        f"BigQuery cannot rename column {column.name!r} in place"
                    )
                    if ChangePointFallback.MIGRATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.MIGRATION)
                    continue
                rename_columns.append(
                    AlterStep(
                        AlterStepRole.RENAME_COLUMN,
                        AlterTableStatement(
                            self,
                            table,
                            RenameColumnAction(
                                self,
                                old_name=column.name,
                                new_name=column.new_name,
                            ),
                        ),
                        target=column.new_name,
                    )
                )
            elif column.operation is TableObjectOperation.CREATE:
                if not isinstance(column.new_declaration, ColumnDefinition):
                    refusal_reasons.append(
                        f"column {column.name!r} was not supplied as a ColumnDefinition, "
                        "so its ADD COLUMN statement cannot be built"
                    )
                    if ChangePointFallback.SUPPLY_DECLARATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_DECLARATION)
                    continue
                add_columns.append(
                    AlterStep(
                        AlterStepRole.ADD_COLUMN,
                        AlterTableStatement(
                            self,
                            table,
                            AddColumnAction(self, column.new_declaration),
                        ),
                        target=column.name,
                    )
                )
            elif column.operation is TableObjectOperation.REORDER:
                refusal_reasons.append(
                    f"GoogleSQL has no FIRST / AFTER position clause, so column "
                    f"{column.name!r} cannot be reordered in place; recreate the table "
                    "with the new column order"
                )
                if ChangePointFallback.REBUILD not in refusal_alternatives:
                    refusal_alternatives.append(ChangePointFallback.REBUILD)
            else:
                old_declaration = column.old_declaration
                new_declaration = column.new_declaration
                if not isinstance(old_declaration, ColumnDefinition) or not isinstance(
                    new_declaration, ColumnDefinition
                ):
                    refusal_reasons.append(
                        f"column {column.name!r} has no full old/new ColumnDefinition pair, "
                        "so its type, nullability and default cannot be compared or altered"
                    )
                    if ChangePointFallback.SUPPLY_DECLARATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_DECLARATION)
                    continue
                if column.data_change or old_declaration.data_type != new_declaration.data_type:
                    refusal_reasons.append(
                        f"BigQuery cannot change the type of column {column.name!r} in place; "
                        "GoogleSQL has no ALTER COLUMN SET DATA TYPE, so the table is "
                        "recreated and its rows copied"
                    )
                    if ChangePointFallback.REBUILD not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.REBUILD)
                    requires_data = True
                    continue

                old_not_null = any(
                    isinstance(constraint.branch, ColumnNotNullConstraint)
                    for constraint in old_declaration.constraints
                )
                new_not_null = any(
                    isinstance(constraint.branch, ColumnNotNullConstraint)
                    for constraint in new_declaration.constraints
                )

                old_default_present = False
                new_default_present = False
                old_default_value = None
                new_default_value = None
                for constraint in old_declaration.constraints:
                    if isinstance(constraint.branch, ColumnDefaultConstraint):
                        old_default_present = True
                        old_default_value = constraint.branch.value
                        break
                for constraint in new_declaration.constraints:
                    if isinstance(constraint.branch, ColumnDefaultConstraint):
                        new_default_present = True
                        new_default_value = constraint.branch.value
                        break

                same_default = old_default_present == new_default_present
                if old_default_present and new_default_present:
                    same_default = old_default_value is new_default_value or (
                        type(old_default_value) is type(new_default_value)
                        and repr(old_default_value) == repr(new_default_value)
                    )

                built_alter = False
                if old_not_null != new_not_null:
                    if not self.supports_alter_column_nullability():
                        refusal_reasons.append(
                            f"BigQuery cannot change the nullability of column " f"{column.name!r}"
                        )
                        if ChangePointFallback.MIGRATION not in refusal_alternatives:
                            refusal_alternatives.append(ChangePointFallback.MIGRATION)
                    else:
                        operation = (
                            ColumnAlterOperation.SET_NOT_NULL
                            if new_not_null
                            else ColumnAlterOperation.DROP_NOT_NULL
                        )
                        modify_columns.append(
                            AlterStep(
                                AlterStepRole.MODIFY_COLUMN,
                                AlterTableStatement(
                                    self,
                                    table,
                                    AlterColumnAction(self, column.name, operation),
                                ),
                                target=column.name,
                            )
                        )
                        built_alter = True
                        if new_not_null:
                            requires_data = True

                if not same_default:
                    if not self.supports_alter_column_default():
                        refusal_reasons.append(
                            f"BigQuery cannot change the default of column {column.name!r}"
                        )
                        if ChangePointFallback.MIGRATION not in refusal_alternatives:
                            refusal_alternatives.append(ChangePointFallback.MIGRATION)
                    else:
                        if new_default_present:
                            operation = ColumnAlterOperation.SET_DEFAULT
                            statement = AlterTableStatement(
                                self,
                                table,
                                AlterColumnAction(
                                    self,
                                    column.name,
                                    operation,
                                    new_value=new_default_value,
                                ),
                            )
                        else:
                            statement = AlterTableStatement(
                                self,
                                table,
                                AlterColumnAction(
                                    self,
                                    column.name,
                                    ColumnAlterOperation.DROP_DEFAULT,
                                ),
                            )
                        modify_columns.append(
                            AlterStep(
                                AlterStepRole.MODIFY_COLUMN,
                                statement,
                                target=column.name,
                            )
                        )
                        built_alter = True

                if not built_alter and old_not_null == new_not_null and same_default:
                    refusal_reasons.append(
                        f"column {column.name!r} changed outside the type, nullability "
                        "and default facts BigQuery can alter; the change is not expressible "
                        "as an ALTER COLUMN statement"
                    )
                    if ChangePointFallback.SUPPLY_DECLARATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_DECLARATION)

        column_comment_requested = False
        table_comment = None
        for comment in request.comments or ():
            if comment.target is CommentTarget.COLUMN:
                column_comment_requested = True
            else:
                table_comment = comment
        if column_comment_requested:
            refusal_reasons.append(
                "BigQuery column descriptions are spelled ALTER COLUMN ... SET "
                "OPTIONS(description = ...); this backend models no such statement "
                "class, so the change is not emitted as a placeholder"
            )
            if ChangePointFallback.SEPARATE_STATEMENT not in refusal_alternatives:
                refusal_alternatives.append(ChangePointFallback.SEPARATE_STATEMENT)

        if table_comment is not None:
            text = None if table_comment.clear else table_comment.new_text
            table_option_steps.append(
                AlterStep(
                    AlterStepRole.TABLE_OPTIONS,
                    BigQueryAlterTableSetOptionsStatement(self, table, (("description", text),)),
                    target="table_options",
                )
            )
        elif request.table_options is not None:
            new_options = request.table_options.new
            option_pairs = None
            if isinstance(new_options, (tuple, list)) and new_options:
                if all(isinstance(pair, (tuple, list)) and len(pair) == 2 for pair in new_options):
                    option_pairs = tuple((pair[0], pair[1]) for pair in new_options)
            elif isinstance(new_options, CreateTableOptions) and isinstance(
                new_options.comment, TableCommentClause
            ):
                option_pairs = (("description", new_options.comment.comment),)
            if option_pairs is None:
                refusal_reasons.append(
                    "BigQuery ALTER TABLE SET OPTIONS needs an option pair list or a "
                    "table comment clause; the supplied table options carry no expressible "
                    "BigQuery option"
                )
                if ChangePointFallback.SUPPLY_DECLARATION not in refusal_alternatives:
                    refusal_alternatives.append(ChangePointFallback.SUPPLY_DECLARATION)
            else:
                table_option_steps.append(
                    AlterStep(
                        AlterStepRole.TABLE_OPTIONS,
                        BigQueryAlterTableSetOptionsStatement(self, table, option_pairs),
                        target="table_options",
                    )
                )

        for constraint in request.constraints:
            if constraint.operation is TableObjectOperation.CREATE:
                if constraint.kind is not ConstraintKind.FOREIGN_KEY:
                    refusal_reasons.append(
                        "BigQuery ALTER TABLE can add only a NOT ENFORCED foreign key; "
                        f"constraint kind {constraint.kind.value!r} is not addable"
                    )
                    if ChangePointFallback.MIGRATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.MIGRATION)
                    continue
                if not constraint.name:
                    refusal_reasons.append(
                        "an added BigQuery foreign key must be named so it can be dropped later"
                    )
                    if ChangePointFallback.SUPPLY_FIELD not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_FIELD)
                    continue
                declaration = constraint.declaration
                if not isinstance(declaration, TableConstraint) or not isinstance(
                    declaration.branch, TableForeignKeyConstraint
                ):
                    refusal_reasons.append(
                        f"constraint {constraint.name!r} was not supplied as a live "
                        "TableConstraint foreign-key declaration"
                    )
                    if ChangePointFallback.SUPPLY_DECLARATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_DECLARATION)
                    continue
                if not declaration.name or declaration.name != constraint.name:
                    refusal_reasons.append(
                        f"constraint {constraint.name!r} does not match the name on its "
                        "live foreign-key declaration"
                    )
                    if ChangePointFallback.SUPPLY_DECLARATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_DECLARATION)
                    continue
                if not declaration.not_enforced:
                    refusal_reasons.append(
                        f"BigQuery foreign key {constraint.name!r} must be declared " "NOT ENFORCED"
                    )
                    if ChangePointFallback.OTHER_CLAUSE not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.OTHER_CLAUSE)
                    continue
                add_constraints.append(
                    AlterStep(
                        AlterStepRole.ADD_CONSTRAINT,
                        AlterTableStatement(
                            self,
                            table,
                            AddTableConstraintAction(self, declaration),
                        ),
                        target=constraint.name,
                    )
                )
            elif constraint.operation is TableObjectOperation.DROP:
                if constraint.kind is not ConstraintKind.FOREIGN_KEY:
                    refusal_reasons.append(
                        "BigQuery DROP CONSTRAINT reaches only named foreign keys; "
                        f"constraint kind {constraint.kind.value!r} is not droppable"
                    )
                    if ChangePointFallback.MIGRATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.MIGRATION)
                    continue
                if not constraint.name:
                    refusal_reasons.append(
                        "a dropped BigQuery constraint must be addressed by name"
                    )
                    if ChangePointFallback.SUPPLY_FIELD not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_FIELD)
                    continue
                drop_constraints.append(
                    AlterStep(
                        AlterStepRole.DROP_CONSTRAINT,
                        AlterTableStatement(
                            self,
                            table,
                            DropTableConstraintAction(self, constraint.name),
                        ),
                        target=constraint.name,
                    )
                )
            elif constraint.operation is TableObjectOperation.ALTER:
                old_declaration = constraint.old_declaration
                new_declaration = constraint.declaration
                if constraint.kind is not ConstraintKind.FOREIGN_KEY:
                    refusal_reasons.append(
                        "BigQuery cannot redefine a constraint of kind "
                        f"{constraint.kind.value!r}; only a named foreign key can be "
                        "dropped and re-added"
                    )
                    if ChangePointFallback.MIGRATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.MIGRATION)
                    continue
                if (
                    not isinstance(old_declaration, TableConstraint)
                    or not isinstance(old_declaration.branch, TableForeignKeyConstraint)
                    or not isinstance(new_declaration, TableConstraint)
                    or not isinstance(new_declaration.branch, TableForeignKeyConstraint)
                ):
                    refusal_reasons.append(
                        f"constraint {constraint.name!r} was not supplied as a live "
                        "TableConstraint foreign-key declaration pair"
                    )
                    if ChangePointFallback.SUPPLY_DECLARATION not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_DECLARATION)
                    continue
                old_name = old_declaration.name
                new_name = new_declaration.name
                if not old_name or not new_name:
                    refusal_reasons.append(
                        "a redefined BigQuery foreign key needs both its old and new names"
                    )
                    if ChangePointFallback.SUPPLY_FIELD not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.SUPPLY_FIELD)
                    continue
                if not new_declaration.not_enforced:
                    refusal_reasons.append(
                        f"BigQuery foreign key {new_name!r} must be declared NOT ENFORCED"
                    )
                    if ChangePointFallback.OTHER_CLAUSE not in refusal_alternatives:
                        refusal_alternatives.append(ChangePointFallback.OTHER_CLAUSE)
                    continue
                drop_constraints.append(
                    AlterStep(
                        AlterStepRole.DROP_CONSTRAINT,
                        AlterTableStatement(
                            self,
                            table,
                            DropTableConstraintAction(self, old_name),
                        ),
                        target=old_name,
                    )
                )
                add_constraints.append(
                    AlterStep(
                        AlterStepRole.ADD_CONSTRAINT,
                        AlterTableStatement(
                            self,
                            table,
                            AddTableConstraintAction(self, new_declaration),
                        ),
                        target=new_name,
                    )
                )
            else:
                refusal_reasons.append(
                    "BigQuery has no RENAME CONSTRAINT statement; drop and re-add the "
                    "foreign key under its new name instead"
                )
                if ChangePointFallback.MIGRATION not in refusal_alternatives:
                    refusal_alternatives.append(ChangePointFallback.MIGRATION)

        if request.rename:
            if not self.supports_rename_table():
                refusal_reasons.append("BigQuery cannot rename this table in place")
                if ChangePointFallback.MIGRATION not in refusal_alternatives:
                    refusal_alternatives.append(ChangePointFallback.MIGRATION)
            else:
                rename_table.append(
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

        honoured = tuple(item.value for item in request.requested)

        if refusal_reasons:
            reason = "; ".join(refusal_reasons)
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=tuple(refusal_alternatives),
                reason=reason,
                property_reports=suggestion_property_reports(
                    honoured, (), {name: reason for name in honoured}
                ),
                requires_data=requires_data,
            )

        steps = tuple(
            drop_constraints
            + drop_columns
            + modify_columns
            + rename_columns
            + add_columns
            + add_constraints
            + table_option_steps
            + rename_table
        )
        if not steps:
            no_step_reason = "no BigQuery ALTER statement is available for the requested changes"
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.MIGRATION,),
                reason=no_step_reason,
                property_reports=suggestion_property_reports(
                    honoured, (), {name: no_step_reason for name in honoured}
                ),
            )

        payload = tuple(step.statement for step in steps if step.statement is not None)
        if len(payload) != len(steps):
            missing_payload_reason = (
                "some planned ALTER steps have no expression payload; the chain "
                "cannot be executed as reported"
            )
            return AlterTableSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                alternatives=(ChangePointFallback.MIGRATION,),
                reason=missing_payload_reason,
                property_reports=suggestion_property_reports(
                    honoured, (), {name: missing_payload_reason for name in honoured}
                ),
            )

        transactional = dialect_transactional_ddl(self)
        return AlterTableSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            steps=steps,
            statements=payload,
            ordered=True,
            failure_policy=failure_policy(transactional, len(steps) or 1),
            advisories=chain_advisories(transactional, len(steps) or 1),
            property_reports=suggestion_property_reports(honoured, honoured),
            requires_data=requires_data,
        )
