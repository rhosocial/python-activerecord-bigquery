# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/alter_table_suggestion.py
"""BigQuery's per-operation ALTER TABLE answers.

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

Every operation is its own protocol, request and value class.  There is no
family method: each ``suggest_alter_<operation>`` answers exactly its request.
"""

from __future__ import annotations

from ....expression.objects import Table
from ....expression.statements import (
    AddColumnAction,
    AddTableConstraintAction,
    AlterColumnAction,
    AlterTableStatement,
    ColumnAlterOperation,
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
from ....suggestion import (
    AlterAddColumnRequest,
    AlterAddColumnSuggestion,
    AlterAddConstraintRequest,
    AlterAddConstraintSuggestion,
    AlterAddIndexRequest,
    AlterAddIndexSuggestion,
    AlterAddPrimaryKeyRequest,
    AlterAddPrimaryKeySuggestion,
    AlterAlterSequenceRequest,
    AlterAlterSequenceSuggestion,
    AlterCommentRequest,
    AlterCommentSuggestion,
    AlterCreateSequenceRequest,
    AlterCreateSequenceSuggestion,
    AlterDropColumnRequest,
    AlterDropColumnSuggestion,
    AlterDropConstraintRequest,
    AlterDropConstraintSuggestion,
    AlterDropIndexRequest,
    AlterDropIndexSuggestion,
    AlterDropPrimaryKeyRequest,
    AlterDropPrimaryKeySuggestion,
    AlterDropSequenceRequest,
    AlterDropSequenceSuggestion,
    AlterModifyColumnRequest,
    AlterModifyColumnSuggestion,
    AlterPartitionRequest,
    AlterPartitionSuggestion,
    AlterRenameColumnRequest,
    AlterRenameColumnSuggestion,
    AlterRenameConstraintRequest,
    AlterRenameConstraintSuggestion,
    AlterRenameIndexRequest,
    AlterRenameIndexSuggestion,
    AlterRenameTableRequest,
    AlterRenameTableSuggestion,
    AlterReorderColumnRequest,
    AlterReorderColumnSuggestion,
    AlterStep,
    AlterStepRole,
    AlterTableOptionsRequest,
    AlterTableOptionsSuggestion,
    ChangePointFallback,
    CommentTarget,
    TableObjectOperation,
)
from ..expression.statements.table_options import BigQueryAlterTableSetOptionsStatement
from ._common import _alter_refused, _alter_valued, _column_default

__all__ = ["BigQueryAlterTableSuggestionMixin"]

#: The route for an ALTER operation BigQuery does not have.
_NO_ALTER_REASON = (
    "BigQuery has no ALTER TABLE statement for this operation; "
    "the change has to be taken outside this statement"
)


class BigQueryAlterTableSuggestionMixin:
    """Answer each in-place ALTER operation, or the route it needs instead."""

    # -- columns ----------------------------------------------------------

    def suggest_alter_add_column(self, request: AlterAddColumnRequest) -> AlterAddColumnSuggestion:
        """Add one column; a position marker is not part of GoogleSQL."""
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterAddColumnSuggestion,
                "ALTER TABLE ... ADD COLUMN needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if request.position is not None:
            return _alter_refused(
                request,
                AlterAddColumnSuggestion,
                "GoogleSQL has no FIRST / AFTER position clause, so a column cannot be "
                "added at a position; recreate the table with the new column order",
                fallbacks=(ChangePointFallback.REBUILD,),
            )
        declaration = request.declaration
        if not isinstance(declaration, ColumnDefinition):
            return _alter_refused(
                request,
                AlterAddColumnSuggestion,
                "the column was not supplied as a ColumnDefinition, so its ADD COLUMN "
                "statement cannot be built",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if request.if_not_exists and not self.supports_add_column_if_not_exists():
            return _alter_refused(
                request,
                AlterAddColumnSuggestion,
                "this dialect cannot spell ADD COLUMN IF NOT EXISTS",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        step = AlterStep(
            AlterStepRole.ADD_COLUMN,
            AlterTableStatement(
                self,
                request.table,
                AddColumnAction(self, declaration, if_not_exists=request.if_not_exists or None),
            ),
            target=declaration.name,
        )
        return _alter_valued(self, request, AlterAddColumnSuggestion, (step,))

    def suggest_alter_drop_column(
        self, request: AlterDropColumnRequest
    ) -> AlterDropColumnSuggestion:
        """Drop one column where the dialect can drop columns at all."""
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterDropColumnSuggestion,
                "ALTER TABLE ... DROP COLUMN needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if not self.supports_drop_column():
            return _alter_refused(
                request,
                AlterDropColumnSuggestion,
                f"BigQuery cannot drop column {request.name!r} in place",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        if request.if_exists and not self.supports_drop_column_if_exists():
            return _alter_refused(
                request,
                AlterDropColumnSuggestion,
                "this dialect cannot spell DROP COLUMN IF EXISTS",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        step = AlterStep(
            AlterStepRole.DROP_COLUMN,
            AlterTableStatement(
                self,
                request.table,
                DropColumnAction(self, request.name, if_exists=request.if_exists or None),
            ),
            target=request.name,
        )
        return _alter_valued(self, request, AlterDropColumnSuggestion, (step,))

    def suggest_alter_rename_column(
        self, request: AlterRenameColumnRequest
    ) -> AlterRenameColumnSuggestion:
        """Rename one column where the dialect has a RENAME COLUMN production."""
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterRenameColumnSuggestion,
                "ALTER TABLE ... RENAME COLUMN needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if not self.supports_rename_column():
            return _alter_refused(
                request,
                AlterRenameColumnSuggestion,
                f"BigQuery cannot rename column {request.name!r} in place",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        step = AlterStep(
            AlterStepRole.RENAME_COLUMN,
            AlterTableStatement(
                self,
                request.table,
                RenameColumnAction(self, old_name=request.name, new_name=request.new_name),
            ),
            target=request.new_name,
        )
        return _alter_valued(self, request, AlterRenameColumnSuggestion, (step,))

    def suggest_alter_modify_column(
        self, request: AlterModifyColumnRequest
    ) -> AlterModifyColumnSuggestion:
        """Change a column's nullability and default; a type change is a rebuild."""
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterModifyColumnSuggestion,
                "ALTER TABLE ... ALTER COLUMN needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        old_declaration = request.old_declaration
        new_declaration = request.new_declaration
        if not isinstance(old_declaration, ColumnDefinition) or not isinstance(
            new_declaration, ColumnDefinition
        ):
            return _alter_refused(
                request,
                AlterModifyColumnSuggestion,
                f"column {request.name!r} has no full old/new ColumnDefinition pair, "
                "so its type, nullability and default cannot be compared or altered",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if request.data_change or old_declaration.data_type != new_declaration.data_type:
            return _alter_refused(
                request,
                AlterModifyColumnSuggestion,
                f"BigQuery cannot change the type of column {request.name!r} in place; "
                "GoogleSQL has no ALTER COLUMN SET DATA TYPE, so the table is "
                "recreated and its rows copied",
                fallbacks=(ChangePointFallback.REBUILD,),
                requires_data=True,
            )

        old_not_null = any(
            isinstance(constraint.branch, ColumnNotNullConstraint)
            for constraint in old_declaration.constraints
        )
        new_not_null = any(
            isinstance(constraint.branch, ColumnNotNullConstraint)
            for constraint in new_declaration.constraints
        )
        old_default = _column_default(old_declaration)
        new_default = _column_default(new_declaration)
        default_present = (old_default[0], new_default[0])
        same_default = default_present[0] == default_present[1]
        if same_default and default_present[0]:
            same_default = old_default[1] is new_default[1] or (
                type(old_default[1]) is type(new_default[1])
                and repr(old_default[1]) == repr(new_default[1])
            )

        refusal_reason = ""
        fallbacks = ()
        steps = []
        requires_data = bool(request.needs_backfill)
        if old_not_null != new_not_null:
            if not self.supports_alter_column_nullability():
                refusal_reason = (
                    f"BigQuery cannot change the nullability of column {request.name!r}"
                )
                fallbacks = (ChangePointFallback.MIGRATION,)
            else:
                steps.append(
                    AlterStep(
                        AlterStepRole.MODIFY_COLUMN,
                        AlterTableStatement(
                            self,
                            request.table,
                            AlterColumnAction(
                                self,
                                request.name,
                                (
                                    ColumnAlterOperation.SET_NOT_NULL
                                    if new_not_null
                                    else ColumnAlterOperation.DROP_NOT_NULL
                                ),
                            ),
                        ),
                        target=request.name,
                    )
                )
                if new_not_null:
                    requires_data = True
        if not same_default:
            if not self.supports_alter_column_default():
                refusal_reason = f"BigQuery cannot change the default of column {request.name!r}"
                fallbacks = (ChangePointFallback.MIGRATION,)
            elif new_default[0]:
                steps.append(
                    AlterStep(
                        AlterStepRole.MODIFY_COLUMN,
                        AlterTableStatement(
                            self,
                            request.table,
                            AlterColumnAction(
                                self,
                                request.name,
                                ColumnAlterOperation.SET_DEFAULT,
                                new_value=new_default[1],
                            ),
                        ),
                        target=request.name,
                    )
                )
            else:
                steps.append(
                    AlterStep(
                        AlterStepRole.MODIFY_COLUMN,
                        AlterTableStatement(
                            self,
                            request.table,
                            AlterColumnAction(
                                self, request.name, ColumnAlterOperation.DROP_DEFAULT
                            ),
                        ),
                        target=request.name,
                    )
                )
        if refusal_reason:
            return _alter_refused(
                request,
                AlterModifyColumnSuggestion,
                refusal_reason,
                fallbacks=fallbacks,
                requires_data=requires_data,
            )
        if not steps:
            return _alter_refused(
                request,
                AlterModifyColumnSuggestion,
                f"column {request.name!r} changed outside the type, nullability and "
                "default facts BigQuery can alter; the change is not expressible as "
                "an ALTER COLUMN statement",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        return _alter_valued(
            self,
            request,
            AlterModifyColumnSuggestion,
            steps,
            requires_data=requires_data,
        )

    def suggest_alter_reorder_column(
        self, request: AlterReorderColumnRequest
    ) -> AlterReorderColumnSuggestion:
        """Refuse a reorder: GoogleSQL has no position clause."""
        return _alter_refused(
            request,
            AlterReorderColumnSuggestion,
            f"GoogleSQL has no FIRST / AFTER position clause, so column "
            f"{request.name!r} cannot be reordered in place; recreate the table "
            "with the new column order",
            fallbacks=(ChangePointFallback.REBUILD,),
        )

    # -- indexes ----------------------------------------------------------

    def suggest_alter_add_index(self, request: AlterAddIndexRequest) -> AlterAddIndexSuggestion:
        """Refuse an index add: BigQuery indexes are SEARCH / AI INDEX objects."""
        return _alter_refused(
            request,
            AlterAddIndexSuggestion,
            _INDEX_REASON,
            fallbacks=(ChangePointFallback.SEPARATE_STATEMENT,),
        )

    def suggest_alter_drop_index(self, request: AlterDropIndexRequest) -> AlterDropIndexSuggestion:
        """Refuse an index drop: BigQuery indexes are SEARCH / AI INDEX objects."""
        return _alter_refused(
            request,
            AlterDropIndexSuggestion,
            _INDEX_REASON,
            fallbacks=(ChangePointFallback.SEPARATE_STATEMENT,),
        )

    def suggest_alter_rename_index(
        self, request: AlterRenameIndexRequest
    ) -> AlterRenameIndexSuggestion:
        """Refuse an index rename: BigQuery indexes are SEARCH / AI INDEX objects."""
        return _alter_refused(
            request,
            AlterRenameIndexSuggestion,
            _INDEX_REASON,
            fallbacks=(ChangePointFallback.SEPARATE_STATEMENT,),
        )

    # -- constraints and the primary key ---------------------------------

    def suggest_alter_add_constraint(
        self, request: AlterAddConstraintRequest
    ) -> AlterAddConstraintSuggestion:
        """Add one named, NOT ENFORCED foreign key; nothing else is addable."""
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterAddConstraintSuggestion,
                "ALTER TABLE ... ADD CONSTRAINT needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        declaration = request.declaration
        if not isinstance(declaration, TableConstraint):
            return _alter_refused(
                request,
                AlterAddConstraintSuggestion,
                "the constraint was not supplied as a live TableConstraint declaration",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if not isinstance(declaration.branch, TableForeignKeyConstraint):
            return _alter_refused(
                request,
                AlterAddConstraintSuggestion,
                "BigQuery ALTER TABLE can add only a NOT ENFORCED foreign key; "
                "another constraint kind is not addable",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        if not declaration.name:
            return _alter_refused(
                request,
                AlterAddConstraintSuggestion,
                "an added BigQuery foreign key must be named so it can be dropped later",
                fallbacks=(ChangePointFallback.SUPPLY_FIELD,),
            )
        if not declaration.not_enforced:
            return _alter_refused(
                request,
                AlterAddConstraintSuggestion,
                f"BigQuery foreign key {declaration.name!r} must be declared NOT ENFORCED",
                fallbacks=(ChangePointFallback.OTHER_CLAUSE,),
            )
        if not self.supports_add_constraint():
            return _alter_refused(
                request,
                AlterAddConstraintSuggestion,
                "this dialect cannot add a constraint to an existing table",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        step = AlterStep(
            AlterStepRole.ADD_CONSTRAINT,
            AlterTableStatement(
                self,
                request.table,
                AddTableConstraintAction(self, declaration),
            ),
            target=declaration.name,
        )
        return _alter_valued(self, request, AlterAddConstraintSuggestion, (step,))

    def suggest_alter_drop_constraint(
        self, request: AlterDropConstraintRequest
    ) -> AlterDropConstraintSuggestion:
        """Drop one named constraint where the dialect can drop constraints."""
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterDropConstraintSuggestion,
                "ALTER TABLE ... DROP CONSTRAINT needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if not request.name:
            return _alter_refused(
                request,
                AlterDropConstraintSuggestion,
                "a dropped BigQuery constraint must be addressed by name",
                fallbacks=(ChangePointFallback.SUPPLY_FIELD,),
            )
        old_declaration = request.old_declaration
        if isinstance(old_declaration, TableConstraint) and not isinstance(
            old_declaration.branch, TableForeignKeyConstraint
        ):
            return _alter_refused(
                request,
                AlterDropConstraintSuggestion,
                "BigQuery DROP CONSTRAINT reaches only named foreign keys; the "
                "supplied declaration is another constraint kind",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        if not self.supports_drop_constraint():
            return _alter_refused(
                request,
                AlterDropConstraintSuggestion,
                "this dialect cannot drop a constraint from an existing table",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        step = AlterStep(
            AlterStepRole.DROP_CONSTRAINT,
            AlterTableStatement(
                self,
                request.table,
                DropTableConstraintAction(self, request.name),
            ),
            target=request.name,
        )
        return _alter_valued(self, request, AlterDropConstraintSuggestion, (step,))

    def suggest_alter_rename_constraint(
        self, request: AlterRenameConstraintRequest
    ) -> AlterRenameConstraintSuggestion:
        """Refuse a constraint rename: there is no RENAME CONSTRAINT statement."""
        return _alter_refused(
            request,
            AlterRenameConstraintSuggestion,
            "BigQuery has no RENAME CONSTRAINT statement; drop and re-add the "
            "foreign key under its new name instead",
            fallbacks=(ChangePointFallback.MIGRATION,),
        )

    def suggest_alter_add_primary_key(
        self, request: AlterAddPrimaryKeyRequest
    ) -> AlterAddPrimaryKeySuggestion:
        """Refuse a primary-key add: it is fixed at CREATE time."""
        return _alter_refused(
            request,
            AlterAddPrimaryKeySuggestion,
            "BigQuery cannot add a primary key after the table is created",
            fallbacks=(ChangePointFallback.MIGRATION,),
        )

    def suggest_alter_drop_primary_key(
        self, request: AlterDropPrimaryKeyRequest
    ) -> AlterDropPrimaryKeySuggestion:
        """Refuse a primary-key drop: it is fixed at CREATE time."""
        return _alter_refused(
            request,
            AlterDropPrimaryKeySuggestion,
            "BigQuery cannot drop a primary key after the table is created",
            fallbacks=(ChangePointFallback.MIGRATION,),
        )

    # -- comments ---------------------------------------------------------

    def suggest_alter_comment(self, request: AlterCommentRequest) -> AlterCommentSuggestion:
        """Set or clear the table description; a column description needs another statement."""
        if request.target is CommentTarget.COLUMN:
            return _alter_refused(
                request,
                AlterCommentSuggestion,
                "BigQuery column descriptions are spelled ALTER COLUMN ... SET "
                "OPTIONS(description = ...); this backend models no such statement "
                "class, so the change is not emitted as a placeholder",
                fallbacks=(ChangePointFallback.SEPARATE_STATEMENT,),
            )
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterCommentSuggestion,
                "ALTER TABLE ... SET OPTIONS needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        text = (
            None
            if request.clear or request.change is TableObjectOperation.DROP
            else request.new_text
        )
        step = AlterStep(
            AlterStepRole.TABLE_OPTIONS,
            BigQueryAlterTableSetOptionsStatement(self, request.table, (("description", text),)),
            target="table_options",
        )
        return _alter_valued(self, request, AlterCommentSuggestion, (step,))

    # -- sequences --------------------------------------------------------

    def suggest_alter_create_sequence(
        self, request: AlterCreateSequenceRequest
    ) -> AlterCreateSequenceSuggestion:
        """Refuse a sequence create: BigQuery has no sequence objects."""
        return _alter_refused(
            request,
            AlterCreateSequenceSuggestion,
            "BigQuery has no sequence objects",
            fallbacks=(ChangePointFallback.MIGRATION,),
        )

    def suggest_alter_drop_sequence(
        self, request: AlterDropSequenceRequest
    ) -> AlterDropSequenceSuggestion:
        """Refuse a sequence drop: BigQuery has no sequence objects."""
        return _alter_refused(
            request,
            AlterDropSequenceSuggestion,
            "BigQuery has no sequence objects",
            fallbacks=(ChangePointFallback.MIGRATION,),
        )

    def suggest_alter_alter_sequence(
        self, request: AlterAlterSequenceRequest
    ) -> AlterAlterSequenceSuggestion:
        """Refuse a sequence alter: BigQuery has no sequence objects."""
        return _alter_refused(
            request,
            AlterAlterSequenceSuggestion,
            "BigQuery has no sequence objects",
            fallbacks=(ChangePointFallback.MIGRATION,),
        )

    # -- table level ------------------------------------------------------

    def suggest_alter_partition(self, request: AlterPartitionRequest) -> AlterPartitionSuggestion:
        """Refuse a partition change: it is a rebuild under an authorised plan."""
        return _alter_refused(
            request,
            AlterPartitionSuggestion,
            "BigQuery has no in-place partition-scheme change; recreate the table "
            "with the target partitioning and copy its rows under an explicitly "
            "authorised plan",
            fallbacks=(
                ChangePointFallback.REBUILD,
                ChangePointFallback.AUTHORISED_PLAN,
            ),
            requires_data=True,
        )

    def suggest_alter_table_options(
        self, request: AlterTableOptionsRequest
    ) -> AlterTableOptionsSuggestion:
        """Set the option pairs GoogleSQL can express; otherwise refuse."""
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterTableOptionsSuggestion,
                "ALTER TABLE ... SET OPTIONS needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        new_options = request.new
        option_pairs = None
        if isinstance(new_options, (tuple, list)) and new_options:
            if all(isinstance(pair, (tuple, list)) and len(pair) == 2 for pair in new_options):
                option_pairs = tuple((pair[0], pair[1]) for pair in new_options)
        elif isinstance(new_options, CreateTableOptions) and isinstance(
            new_options.comment, TableCommentClause
        ):
            option_pairs = (("description", new_options.comment.comment),)
        if option_pairs is None:
            return _alter_refused(
                request,
                AlterTableOptionsSuggestion,
                "BigQuery ALTER TABLE SET OPTIONS needs an option pair list or a "
                "table comment clause; the supplied table options carry no "
                "expressible BigQuery option",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        step = AlterStep(
            AlterStepRole.TABLE_OPTIONS,
            BigQueryAlterTableSetOptionsStatement(self, request.table, option_pairs),
            target="table_options",
        )
        return _alter_valued(self, request, AlterTableOptionsSuggestion, (step,))

    def suggest_alter_rename_table(
        self, request: AlterRenameTableRequest
    ) -> AlterRenameTableSuggestion:
        """Rename the table where the dialect has a RENAME TO production."""
        if not isinstance(request.table, Table):
            return _alter_refused(
                request,
                AlterRenameTableSuggestion,
                "ALTER TABLE ... RENAME TO needs an expression Table reference",
                fallbacks=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if not self.supports_rename_table():
            return _alter_refused(
                request,
                AlterRenameTableSuggestion,
                "BigQuery cannot rename this table in place",
                fallbacks=(ChangePointFallback.MIGRATION,),
            )
        step = AlterStep(
            AlterStepRole.RENAME_TABLE,
            AlterTableStatement(
                self,
                request.table,
                RenameTableAction(self, request.table.name, request.new_name),
            ),
            target=request.new_name,
        )
        return _alter_valued(self, request, AlterRenameTableSuggestion, (step,))


#: Why an index change is refused; SEARCH / AI INDEX are a different family.
_INDEX_REASON = (
    "BigQuery indexes are SEARCH INDEX / AI INDEX objects, created and "
    "dropped by CREATE SEARCH INDEX ... ON <table> / DROP SEARCH INDEX "
    "... ON <table>; this backend models no index statement class and "
    "emits no ALTER TABLE ... INDEX"
)
