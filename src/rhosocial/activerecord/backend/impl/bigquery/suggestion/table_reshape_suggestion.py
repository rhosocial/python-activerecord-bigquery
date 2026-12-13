# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/table_reshape_suggestion.py
"""BigQuery's table-reshape plan: shadow create, batched copy, sequential renames.

BigQuery has no in-place structural rewrite.  There is no ``ALTER COLUMN SET
DATA TYPE``, no ``FIRST`` / ``AFTER`` position clause and no partition-scheme
change; the backend answers the ALTER probes accordingly.  A reshape is
therefore a shadow rebuild: the staging table is created from the caller's full
``CREATE TABLE`` declaration, the rows are copied by the batches the
ActiveRecord layer builds from an ``INSERT ... SELECT`` answer, and the names are
swapped with ``ALTER TABLE ... RENAME TO`` statements.

What this backend can spell, and what it refuses, is fixed here:

* **Rename** -- ``ALTER TABLE ... RENAME TO`` exists in GoogleSQL (a metadata
  operation that keeps the table in the same dataset).  A new-name swap is one
  rename and is reported as atomic.  A replace needs two renames, and because
  this dialect publishes no transactional-DDL answer the pair is reported as a
  ``SEQUENTIAL_WINDOW``: between them the final name is absent, and readers and
  writers of it fail.  A dialect that answers the transactional probe would get
  ``TRANSACTIONAL_RENAMES`` instead.
* **Copy** -- ``INSERT ... SELECT`` into the staging table, with the caller's
  chunk key and batch size; the ActiveRecord layer builds the DML.  A target
  partition (a partition decorator or an exchange/attach form) is refused:
  BigQuery has neither partition DDL nor partition-level DML to spell it.
* **Shadow create** -- the target declaration is re-emitted against the staging
  name, including BigQuery's ``PARTITION BY`` / ``CLUSTER BY`` clause, with
  ``OR REPLACE`` removed and ``IF NOT EXISTS`` turned off.  The rendered
  statement is checked before the answer claims it is executable; a declaration
  with an inline index (BigQuery has only SEARCH INDEX / AI INDEX objects),
  a temporary table, a constraint the grammar cannot spell or a primary key
  without ``NOT ENFORCED`` is refused rather than promised.
* **Native** -- refused.  BigQuery has no complete in-place rebuild plan that
  keeps column definitions, keys and partitioning; the shadow route is the
  executable one.
* **Split / merge** -- shadow routes when the rename is available, with the
  sources retired to backups; otherwise an explicit refusal.
* **Dependents** -- a rename does not rewrite views or materialized views that
  reference the table, so named dependents block the reshape.  A search index
  is a separate object and is never carried by a rename.

The final payload check is the invariant this layer promises: every reported
step carries its own statement, and the suggestion is ``VALUED`` only when the
swap and every copy are actionable.
"""

from __future__ import annotations

from typing import Any, List, Tuple

from ....dialect.exceptions import UnsupportedFeatureError
from ....expression.objects import Table
from ....expression.statements import (
    AlterTableStatement,
    ColumnForeignKeyConstraint,
    ColumnNullableConstraint,
    ColumnPrimaryKeyConstraint,
    CreateTableOptions,
    CreateTableStatement,
    IdentityClause,
    RenameTableAction,
    TableForeignKeyConstraint,
    TablePrimaryKeyConstraint,
)
from ....suggestion import (
    ChangePointFallback,
    DataCopyRequest,
    DataCopyRoute,
    DataCopySuggestion,
    DependentsPolicy,
    IdentityPolicy,
    ReshapeMode,
    ReshapeRoute,
    ReshapeStep,
    ReshapeStepRole,
    ReshapeStrategy,
    SuggestionAnswerStatus,
    SuggestionValueState,
    SwapStrategy,
    TableReshapeRequest,
    TableReshapeSuggestion,
    TableSwapRequest,
    TableSwapSuggestion,
    dialect_transactional_ddl,
    suggestion_property_reports,
)
from ..expression.statements.partition import BigQueryCreateTableStatement

__all__ = ["BigQueryTableReshapeSuggestionMixin"]


class BigQueryTableReshapeSuggestionMixin:
    """Answer reshape, swap and copy for BigQuery's shadow route."""

    def suggest_table_swap(self, request: TableSwapRequest) -> TableSwapSuggestion:
        final_name = request.resolved_final_name
        staging_name = request.staging_name

        if not self.supports_rename_table():
            reason = (
                "BigQuery spells a table rename as ALTER TABLE ... RENAME TO, and this "
                "dialect reports no table rename capability; no swap can be planned"
            )
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason=reason,
                alternatives=(ChangePointFallback.MIGRATION,),
            )

        if request.table is not None and not isinstance(request.table, Table):
            reason = "a replace swap needs the old table as an expression Table reference"
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
            )

        requested_names = [staging_name, final_name]
        if request.backup_name is not None:
            requested_names.append(request.backup_name)
        if any("." in name or "$" in name for name in requested_names):
            reason = (
                "BigQuery's RENAME TO takes a bare table name in the same dataset; a "
                "qualified or partition-decorated name cannot be expressed"
            )
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )

        if staging_name == final_name:
            reason = "the staging and final names must differ"
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )

        if request.table is not None and getattr(request.table, "partition", None) is not None:
            reason = "a partition-decorated reference names a partition, not a table to rename"
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )

        if request.table is None:
            staging = Table(self, staging_name)
            target = Table(self, final_name)
            statement = AlterTableStatement(
                self,
                staging,
                RenameTableAction(self, staging_name, final_name),
            )
            rollback = AlterTableStatement(
                self,
                target,
                RenameTableAction(self, final_name, staging_name),
            )
            step = ReshapeStep(ReshapeStepRole.SWAP_AFTER, statement, target=final_name)
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.SATISFIED,
                state=SuggestionValueState.VALUED,
                strategy=SwapStrategy.ATOMIC_MULTI_RENAME,
                atomic=True,
                window="0",
                steps=(step,),
                statements=(statement,),
                rollback_statements=(rollback,),
            )

        table = request.table
        if request.backup_name in (staging_name, table.name):
            reason = "staging, backup and the old table must all have distinct names"
            return TableSwapSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                strategy=SwapStrategy.UNSUPPORTED,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )

        catalog_name = getattr(table, "catalog_name", None)
        schema_name = getattr(table, "schema_name", None)
        staging = Table(self, staging_name, catalog_name=catalog_name, schema_name=schema_name)
        backup = Table(
            self, request.backup_name, catalog_name=catalog_name, schema_name=schema_name
        )
        final = Table(self, final_name, catalog_name=catalog_name, schema_name=schema_name)

        to_backup = AlterTableStatement(
            self,
            table,
            RenameTableAction(self, table.name, request.backup_name),
        )
        to_final = AlterTableStatement(
            self,
            staging,
            RenameTableAction(self, staging_name, final_name),
        )
        back_to_staging = AlterTableStatement(
            self,
            final,
            RenameTableAction(self, final_name, staging_name),
        )
        backup_to_old = AlterTableStatement(
            self,
            backup,
            RenameTableAction(self, request.backup_name, table.name),
        )
        before = ReshapeStep(ReshapeStepRole.SWAP_BEFORE, to_backup, target=request.backup_name)
        after = ReshapeStep(ReshapeStepRole.SWAP_AFTER, to_final, target=final_name)

        transactional = dialect_transactional_ddl(self)
        if transactional:
            strategy = SwapStrategy.TRANSACTIONAL_RENAMES
            atomic = True
            window = "0"
        else:
            strategy = SwapStrategy.SEQUENTIAL_WINDOW
            atomic = False
            window = (
                "between the rename to the backup and the rename to the final name the "
                "final name is absent; readers and writers of it fail until the second "
                "rename commits, and this dialect reports no transactional DDL to undo "
                "the pair as a unit"
            )
        return TableSwapSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            strategy=strategy,
            atomic=atomic,
            window=window,
            steps=(before, after),
            statements=(to_backup, to_final),
            rollback_statements=(back_to_staging, backup_to_old),
        )

    def suggest_data_copy(self, request: DataCopyRequest) -> DataCopySuggestion:
        if not isinstance(request.source, Table) or not isinstance(request.target, Table):
            reason = "a copy needs expression Table references on both sides"
            return DataCopySuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                route=DataCopyRoute.UNSUPPORTED,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
            )

        if request.online:
            reason = (
                "BigQuery has no change-capture stream to keep a table writable while "
                "its rows are copied; a consistent shadow copy needs a quiet window"
            )
            return DataCopySuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                route=DataCopyRoute.UNSUPPORTED,
                reason=reason,
                alternatives=(
                    ChangePointFallback.AUTHORISED_PLAN,
                    ChangePointFallback.MIGRATION,
                ),
            )

        if request.target_partition is not None:
            reason = (
                "BigQuery has no partition exchange or attach statement, and its copy "
                "route is INSERT ... SELECT into the whole table; a partition-scoped "
                "copy is a full table rebuild"
            )
            return DataCopySuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                route=DataCopyRoute.UNSUPPORTED,
                reason=reason,
                alternatives=(
                    ChangePointFallback.REBUILD,
                    ChangePointFallback.AUTHORISED_PLAN,
                ),
            )

        if not request.chunk_key:
            reason = (
                "an INSERT ... SELECT copy needs a chunk key; the caller supplies one "
                "that identifies each batch"
            )
            return DataCopySuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                route=DataCopyRoute.UNSUPPORTED,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )

        return DataCopySuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            route=DataCopyRoute.INSERT_SELECT,
            chunk_key=request.chunk_key,
            batch_limit=request.batch_size,
            order_key=request.order_key or request.chunk_key,
            identity_policy=(
                IdentityPolicy.PRESERVE if request.preserve_identity else IdentityPolicy.RESET
            ),
            requires_quiesce=True,
            requires_data=True,
        )

    def suggest_table_reshape(self, request: TableReshapeRequest) -> TableReshapeSuggestion:
        route = (
            ReshapeRoute.SHADOW if request.mode is ReshapeMode.RESHAPE else ReshapeRoute.SPLIT_MERGE
        )
        requested = tuple(str(item) for item in request.requested)

        if not all(isinstance(item, Table) for item in request.sources) or not all(
            isinstance(item, Table) for item in request.targets
        ):
            reason = "a reshape needs expression Table references for sources and targets"
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if any(
            getattr(item, "partition", None) is not None
            for item in request.sources + request.targets
        ):
            reason = (
                "a partition-decorated reference names a partition, not a table the "
                "reshape can recreate or rename"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if request.strategy is ReshapeStrategy.NATIVE:
            reason = (
                "BigQuery has no complete in-place structural rewrite: there is no "
                "ALTER COLUMN SET DATA TYPE, no column reorder and no partition-scheme "
                "change, and the reshape request carries no source declaration for a "
                "safe ALTER diff; the shadow rebuild is the executable route"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=ReshapeRoute.NATIVE,
                reason=reason,
                alternatives=(
                    ChangePointFallback.REBUILD,
                    ChangePointFallback.MIGRATION,
                ),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if request.online:
            reason = (
                "BigQuery has no change-capture stream to keep a table writable while "
                "a shadow copy runs; an authorised quiet window is required"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(
                    ChangePointFallback.AUTHORISED_PLAN,
                    ChangePointFallback.MIGRATION,
                ),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if request.target_partition is not None:
            reason = (
                "BigQuery has no partition exchange or attach statement; a target "
                "partition cannot be filled by the INSERT ... SELECT copy, so the "
                "partition-scoped reshape is a full table rebuild"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                dependents_policy=DependentsPolicy.UNKNOWN,
                reason=reason,
                alternatives=(
                    ChangePointFallback.REBUILD,
                    ChangePointFallback.AUTHORISED_PLAN,
                ),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if request.dependents:
            reason = (
                "BigQuery's table rename rewrites only the table's own metadata; views, "
                "materialized views and other objects that reference the table keep the "
                "old path, and no dependent rebuild was supplied for them"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                dependents_policy=DependentsPolicy.BLOCK,
                reason=reason,
                alternatives=(
                    ChangePointFallback.AUTHORISED_PLAN,
                    ChangePointFallback.SEPARATE_STATEMENT,
                ),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if not self.supports_rename_table():
            reason = (
                "the shadow route needs ALTER TABLE ... RENAME TO to make the staging "
                "tables visible, and this dialect reports no table rename capability"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(
                    ChangePointFallback.MIGRATION,
                    ChangePointFallback.REBUILD,
                ),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if len(request.target_declarations) != len(request.targets):
            reason = (
                "a shadow table needs the caller's full CREATE TABLE declaration per "
                "target; the backend cannot introspect the source structure offline"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if not all(
            isinstance(declaration, CreateTableStatement)
            for declaration in request.target_declarations
        ):
            reason = (
                "the target declaration must be a CreateTableStatement expression so "
                "the staging table can be created exactly"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if request.mode is ReshapeMode.SPLIT and not request.split_rules:
            reason = "a split needs the per-target split rules that select each target's rows"
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if request.mode is ReshapeMode.MERGE and not request.merge_rules:
            reason = "a merge needs the per-source merge rules that map each source's rows"
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if not request.staging_names or len(request.staging_names) != len(request.targets):
            reason = "the shadow route needs one staging name per target"
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        if request.mode is ReshapeMode.RESHAPE:
            needs_backup = request.targets[0].name == request.sources[0].name
            if needs_backup and (not request.backup_names or len(request.backup_names) != 1):
                reason = "replacing the source table needs one backup name"
                return TableReshapeSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    mode=request.mode,
                    route=route,
                    reason=reason,
                    alternatives=(ChangePointFallback.SUPPLY_FIELD,),
                    property_reports=suggestion_property_reports(
                        requested, (), {name: reason for name in requested}
                    ),
                )
        elif not request.backup_names or len(request.backup_names) != len(request.sources):
            reason = (
                "a split or merge retires every source to a backup; one backup name "
                "per source is required"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        source_names = tuple(item.name for item in request.sources)
        target_names = tuple(item.name for item in request.targets)
        staging_names = tuple(request.staging_names)
        backup_names = tuple(request.backup_names)
        name_conflicts: List[str] = []
        if len(set(source_names)) != len(source_names):
            name_conflicts.append("source names repeat")
        if len(set(target_names)) != len(target_names):
            name_conflicts.append("target names repeat")
        if len(set(staging_names)) != len(staging_names):
            name_conflicts.append("staging names repeat")
        if len(set(backup_names)) != len(backup_names):
            name_conflicts.append("backup names repeat")
        occupied = source_names + target_names + backup_names
        if any(name in occupied for name in staging_names):
            name_conflicts.append("a staging name collides with a source, target or backup")
        occupied = source_names + target_names + staging_names
        if any(name in occupied for name in backup_names):
            name_conflicts.append("a backup name collides with a source, target or staging")
        if any("." in name or "$" in name for name in staging_names + backup_names):
            name_conflicts.append("staging and backup names must be bare table names")
        if name_conflicts:
            reason = "the reshape names are not usable: " + "; ".join(name_conflicts)
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
                property_reports=suggestion_property_reports(
                    requested, (), {name: reason for name in requested}
                ),
            )

        for declaration in request.target_declarations:
            if declaration.temporary:
                reason = (
                    "a temporary table cannot be the shadow target: BigQuery TEMP "
                    "tables are session-scoped and cannot be renamed for later use"
                )
                return TableReshapeSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    mode=request.mode,
                    route=route,
                    reason=reason,
                    alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                    property_reports=suggestion_property_reports(
                        requested, (), {name: reason for name in requested}
                    ),
                )

            if declaration.indexes:
                reason = (
                    "BigQuery has no inline index in CREATE TABLE; SEARCH INDEX and "
                    "AI INDEX are separate objects created and dropped by their own "
                    "statements, so no index is carried into the staging table"
                )
                return TableReshapeSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    mode=request.mode,
                    route=route,
                    reason=reason,
                    alternatives=(
                        ChangePointFallback.SEPARATE_STATEMENT,
                        ChangePointFallback.AUTHORISED_PLAN,
                    ),
                    property_reports=suggestion_property_reports(
                        requested, (), {name: reason for name in requested}
                    ),
                )

            for column in declaration.columns:
                for constraint in column.constraints:
                    branch = getattr(constraint, "branch", None)
                    if isinstance(branch, ColumnPrimaryKeyConstraint) and not getattr(
                        constraint, "not_enforced", False
                    ):
                        reason = (
                            f"column {column.name!r} declares a primary key without "
                            "NOT ENFORCED; BigQuery's grammar spells only PRIMARY KEY "
                            "NOT ENFORCED"
                        )
                        return TableReshapeSuggestion(
                            status=SuggestionAnswerStatus.REFUSED,
                            state=SuggestionValueState.ABSENT,
                            mode=request.mode,
                            route=route,
                            reason=reason,
                            alternatives=(
                                ChangePointFallback.SUPPLY_DECLARATION,
                                ChangePointFallback.OTHER_CLAUSE,
                            ),
                            property_reports=suggestion_property_reports(
                                requested, (), {name: reason for name in requested}
                            ),
                        )
                    if isinstance(branch, ColumnForeignKeyConstraint) and not getattr(
                        constraint, "not_enforced", False
                    ):
                        reason = (
                            f"column {column.name!r} declares a foreign key without "
                            "NOT ENFORCED; BigQuery's grammar spells only REFERENCES "
                            "... NOT ENFORCED"
                        )
                        return TableReshapeSuggestion(
                            status=SuggestionAnswerStatus.REFUSED,
                            state=SuggestionValueState.ABSENT,
                            mode=request.mode,
                            route=route,
                            reason=reason,
                            alternatives=(
                                ChangePointFallback.SUPPLY_DECLARATION,
                                ChangePointFallback.OTHER_CLAUSE,
                            ),
                            property_reports=suggestion_property_reports(
                                requested, (), {name: reason for name in requested}
                            ),
                        )
                    if isinstance(branch, ColumnNullableConstraint):
                        reason = (
                            f"column {column.name!r} declares the explicit NULL "
                            "modifier, which the BigQuery column grammar does not have"
                        )
                        return TableReshapeSuggestion(
                            status=SuggestionAnswerStatus.REFUSED,
                            state=SuggestionValueState.ABSENT,
                            mode=request.mode,
                            route=route,
                            reason=reason,
                            alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
                            property_reports=suggestion_property_reports(
                                requested, (), {name: reason for name in requested}
                            ),
                        )
                for attribute in column.attributes:
                    if (
                        isinstance(attribute, IdentityClause)
                        and str(attribute.generation).upper() == "ALWAYS"
                    ):
                        reason = (
                            f"column {column.name!r} is a GENERATED ALWAYS identity "
                            "column; BigQuery does not accept explicit values for it, "
                            "so the row copy cannot carry the source keys"
                        )
                        return TableReshapeSuggestion(
                            status=SuggestionAnswerStatus.REFUSED,
                            state=SuggestionValueState.ABSENT,
                            mode=request.mode,
                            route=route,
                            reason=reason,
                            alternatives=(
                                ChangePointFallback.AUTHORISED_PLAN,
                                ChangePointFallback.SUPPLY_DECLARATION,
                            ),
                            property_reports=suggestion_property_reports(
                                requested, (), {name: reason for name in requested}
                            ),
                        )

            for constraint in declaration.table_constraints:
                branch = getattr(constraint, "branch", None)
                if isinstance(branch, TablePrimaryKeyConstraint) and not getattr(
                    constraint, "not_enforced", False
                ):
                    reason = (
                        "the table declares a primary key without NOT ENFORCED; "
                        "BigQuery's grammar spells only PRIMARY KEY (...) NOT ENFORCED"
                    )
                    return TableReshapeSuggestion(
                        status=SuggestionAnswerStatus.REFUSED,
                        state=SuggestionValueState.ABSENT,
                        mode=request.mode,
                        route=route,
                        reason=reason,
                        alternatives=(
                            ChangePointFallback.SUPPLY_DECLARATION,
                            ChangePointFallback.OTHER_CLAUSE,
                        ),
                        property_reports=suggestion_property_reports(
                            requested, (), {name: reason for name in requested}
                        ),
                    )
                if isinstance(branch, TableForeignKeyConstraint) and not getattr(
                    constraint, "not_enforced", False
                ):
                    reason = (
                        "the table declares a foreign key without NOT ENFORCED; "
                        "BigQuery's grammar spells only REFERENCES ... NOT ENFORCED"
                    )
                    return TableReshapeSuggestion(
                        status=SuggestionAnswerStatus.REFUSED,
                        state=SuggestionValueState.ABSENT,
                        mode=request.mode,
                        route=route,
                        reason=reason,
                        alternatives=(
                            ChangePointFallback.SUPPLY_DECLARATION,
                            ChangePointFallback.OTHER_CLAUSE,
                        ),
                        property_reports=suggestion_property_reports(
                            requested, (), {name: reason for name in requested}
                        ),
                    )

        chunk_keys: List[Tuple[str, ...]] = []
        staging_tables: List[Table] = []
        create_steps: List[ReshapeStep] = []
        create_statements: List[Any] = []
        for position, target in enumerate(request.targets):
            declaration = request.target_declarations[position]
            staging = Table(
                self,
                request.staging_names[position],
                catalog_name=getattr(target, "catalog_name", None),
                schema_name=getattr(target, "schema_name", None),
            )
            staging_tables.append(staging)

            chunk_key: Tuple[str, ...] = ()
            for column in declaration.columns:
                for constraint in column.constraints:
                    if isinstance(getattr(constraint, "branch", None), ColumnPrimaryKeyConstraint):
                        chunk_key = (column.name,)
                        break
                if chunk_key:
                    break
            if not chunk_key:
                for constraint in declaration.table_constraints:
                    branch = getattr(constraint, "branch", None)
                    if isinstance(branch, TablePrimaryKeyConstraint):
                        chunk_key = tuple(branch.columns)
                        break
            chunk_keys.append(chunk_key)

            table_options = None
            if declaration.table_options is not None:
                table_options = CreateTableOptions(
                    self,
                    or_replace=False,
                    comment=getattr(declaration.table_options, "comment", None),
                )

            if isinstance(declaration, BigQueryCreateTableStatement):
                statement = BigQueryCreateTableStatement(
                    self,
                    staging,
                    declaration.columns,
                    indexes=declaration.indexes,
                    table_constraints=declaration.table_constraints,
                    temporary=declaration.temporary,
                    if_not_exists=False,
                    inherits=declaration.inherits,
                    tablespace=declaration.tablespace,
                    storage_options=declaration.storage_options,
                    partition=declaration.partition,
                    table_options=table_options,
                    partition_by=declaration.partition_by,
                )
            else:
                statement = CreateTableStatement(
                    self,
                    staging,
                    declaration.columns,
                    indexes=declaration.indexes,
                    table_constraints=declaration.table_constraints,
                    temporary=declaration.temporary,
                    if_not_exists=False,
                    inherits=declaration.inherits,
                    tablespace=declaration.tablespace,
                    storage_options=declaration.storage_options,
                    partition=declaration.partition,
                    table_options=table_options,
                )

            try:
                statement.to_sql()
            except (UnsupportedFeatureError, TypeError, ValueError) as error:
                reason = (
                    f"the staging CREATE for {staging.name!r} is not renderable by "
                    f"BigQuery: {error}"
                )
                return TableReshapeSuggestion(
                    status=SuggestionAnswerStatus.REFUSED,
                    state=SuggestionValueState.ABSENT,
                    mode=request.mode,
                    route=route,
                    reason=reason,
                    alternatives=(
                        ChangePointFallback.SUPPLY_DECLARATION,
                        ChangePointFallback.MIGRATION,
                    ),
                    property_reports=suggestion_property_reports(
                        requested, (), {name: reason for name in requested}
                    ),
                )

            create_steps.append(
                ReshapeStep(ReshapeStepRole.CREATE_STAGING, statement, target=staging.name)
            )
            create_statements.append(statement)

        if any(not key for key in chunk_keys):
            reason = (
                "an INSERT ... SELECT copy needs a declared primary key to use as the "
                "chunk key; supply the target declaration with a PRIMARY KEY NOT ENFORCED"
            )
            return TableReshapeSuggestion(
                status=SuggestionAnswerStatus.REFUSED,
                state=SuggestionValueState.ABSENT,
                mode=request.mode,
                route=route,
                reason=reason,
                alternatives=(
                    ChangePointFallback.SUPPLY_DECLARATION,
                    ChangePointFallback.SUPPLY_FIELD,
                ),
                property_reports=suggestion_property_reports(
                    requested,
                    (),
                    {name: reason for name in requested},
                ),
            )

        copies: List[DataCopySuggestion] = []
        if request.mode is ReshapeMode.MERGE:
            for _ in request.sources:
                copies.append(
                    DataCopySuggestion(
                        status=SuggestionAnswerStatus.SATISFIED,
                        state=SuggestionValueState.VALUED,
                        route=DataCopyRoute.INSERT_SELECT,
                        chunk_key=chunk_keys[0],
                        order_key=chunk_keys[0],
                        identity_policy=IdentityPolicy.PRESERVE,
                        requires_quiesce=True,
                        requires_data=True,
                    )
                )
        else:
            for position in range(len(request.targets)):
                copies.append(
                    DataCopySuggestion(
                        status=SuggestionAnswerStatus.SATISFIED,
                        state=SuggestionValueState.VALUED,
                        route=DataCopyRoute.INSERT_SELECT,
                        chunk_key=chunk_keys[position],
                        order_key=chunk_keys[position],
                        identity_policy=IdentityPolicy.PRESERVE,
                        requires_quiesce=True,
                        requires_data=True,
                    )
                )

        transactional = dialect_transactional_ddl(self)
        swaps: List[TableSwapSuggestion] = []
        swap_steps: List[ReshapeStep] = []
        swap_statements: List[Any] = []
        rollback_all: List[Any] = []
        reshape_window = "0"

        if request.mode is ReshapeMode.SPLIT:
            for position, target in enumerate(request.targets):
                staging = staging_tables[position]
                forward = []
                inverse = []
                steps = []
                if position == 0:
                    source = request.sources[0]
                    backup = Table(
                        self,
                        request.backup_names[0],
                        catalog_name=getattr(source, "catalog_name", None),
                        schema_name=getattr(source, "schema_name", None),
                    )
                    forward.append(
                        AlterTableStatement(
                            self,
                            source,
                            RenameTableAction(self, source.name, backup.name),
                        )
                    )
                    inverse.append(
                        AlterTableStatement(
                            self,
                            backup,
                            RenameTableAction(self, backup.name, source.name),
                        )
                    )
                    steps.append(
                        ReshapeStep(
                            ReshapeStepRole.SWAP_BEFORE,
                            forward[-1],
                            target=backup.name,
                        )
                    )
                forward.append(
                    AlterTableStatement(
                        self,
                        staging,
                        RenameTableAction(self, staging.name, target.name),
                    )
                )
                inverse.append(
                    AlterTableStatement(
                        self,
                        target,
                        RenameTableAction(self, target.name, staging.name),
                    )
                )
                steps.append(
                    ReshapeStep(
                        ReshapeStepRole.SWAP_AFTER,
                        forward[-1],
                        target=target.name,
                    )
                )

                if position == 0:
                    if transactional:
                        strategy = SwapStrategy.TRANSACTIONAL_RENAMES
                        atomic = True
                        window = "0"
                    else:
                        strategy = SwapStrategy.SEQUENTIAL_WINDOW
                        atomic = False
                        window = (
                            "between the source-to-backup rename and the first branch "
                            "rename the source name is absent; the pair is not one "
                            "transaction and later branch renames are separate atomic "
                            "statements"
                        )
                    reshape_window = window
                else:
                    strategy = SwapStrategy.ATOMIC_MULTI_RENAME
                    atomic = True
                    window = "0"

                swaps.append(
                    TableSwapSuggestion(
                        status=SuggestionAnswerStatus.SATISFIED,
                        state=SuggestionValueState.VALUED,
                        strategy=strategy,
                        atomic=atomic,
                        window=window,
                        steps=tuple(steps),
                        statements=tuple(forward),
                        rollback_statements=tuple(reversed(inverse)),
                    )
                )
                swap_steps.extend(steps)
                swap_statements.extend(forward)
                rollback_all.extend(reversed(inverse))

        elif request.mode is ReshapeMode.MERGE:
            forward = []
            inverse = []
            steps = []
            for position, source in enumerate(request.sources):
                backup = Table(
                    self,
                    request.backup_names[position],
                    catalog_name=getattr(source, "catalog_name", None),
                    schema_name=getattr(source, "schema_name", None),
                )
                forward.append(
                    AlterTableStatement(
                        self,
                        source,
                        RenameTableAction(self, source.name, backup.name),
                    )
                )
                inverse.append(
                    AlterTableStatement(
                        self,
                        backup,
                        RenameTableAction(self, backup.name, source.name),
                    )
                )
                steps.append(
                    ReshapeStep(
                        ReshapeStepRole.SWAP_BEFORE,
                        forward[-1],
                        target=backup.name,
                    )
                )
            target = request.targets[0]
            staging = staging_tables[0]
            forward.append(
                AlterTableStatement(
                    self,
                    staging,
                    RenameTableAction(self, staging.name, target.name),
                )
            )
            inverse.append(
                AlterTableStatement(
                    self,
                    target,
                    RenameTableAction(self, target.name, staging.name),
                )
            )
            steps.append(
                ReshapeStep(
                    ReshapeStepRole.SWAP_AFTER,
                    forward[-1],
                    target=target.name,
                )
            )

            if transactional:
                strategy = SwapStrategy.TRANSACTIONAL_RENAMES
                atomic = True
                window = "0"
            else:
                strategy = SwapStrategy.SEQUENTIAL_WINDOW
                atomic = False
                window = (
                    "the sources are renamed to backups one by one and the merged name "
                    "appears only at the final rename; any step can fail before the "
                    "merged name exists, and this dialect reports no transactional DDL "
                    "to undo the chain"
                )
            reshape_window = window

            swaps.append(
                TableSwapSuggestion(
                    status=SuggestionAnswerStatus.SATISFIED,
                    state=SuggestionValueState.VALUED,
                    strategy=strategy,
                    atomic=atomic,
                    window=window,
                    steps=tuple(steps),
                    statements=tuple(forward),
                    rollback_statements=tuple(reversed(inverse)),
                )
            )
            swap_steps.extend(steps)
            swap_statements.extend(forward)
            rollback_all.extend(reversed(inverse))

        else:
            source = request.sources[0]
            target = request.targets[0]
            staging = staging_tables[0]
            forward = []
            inverse = []
            steps = []
            if target.name == source.name:
                backup = Table(
                    self,
                    request.backup_names[0],
                    catalog_name=getattr(source, "catalog_name", None),
                    schema_name=getattr(source, "schema_name", None),
                )
                forward.append(
                    AlterTableStatement(
                        self,
                        source,
                        RenameTableAction(self, source.name, backup.name),
                    )
                )
                inverse.append(
                    AlterTableStatement(
                        self,
                        backup,
                        RenameTableAction(self, backup.name, source.name),
                    )
                )
                steps.append(
                    ReshapeStep(
                        ReshapeStepRole.SWAP_BEFORE,
                        forward[-1],
                        target=backup.name,
                    )
                )
            forward.append(
                AlterTableStatement(
                    self,
                    staging,
                    RenameTableAction(self, staging.name, target.name),
                )
            )
            inverse.append(
                AlterTableStatement(
                    self,
                    target,
                    RenameTableAction(self, target.name, staging.name),
                )
            )
            steps.append(
                ReshapeStep(
                    ReshapeStepRole.SWAP_AFTER,
                    forward[-1],
                    target=target.name,
                )
            )

            if len(forward) == 1:
                strategy = SwapStrategy.ATOMIC_MULTI_RENAME
                atomic = True
                window = "0"
            elif transactional:
                strategy = SwapStrategy.TRANSACTIONAL_RENAMES
                atomic = True
                window = "0"
            else:
                strategy = SwapStrategy.SEQUENTIAL_WINDOW
                atomic = False
                window = (
                    "between the rename to the backup and the rename to the final name "
                    "the final name is absent; readers and writers of it fail until the "
                    "second rename commits, and this dialect reports no transactional DDL "
                    "to undo the pair as a unit"
                )
            reshape_window = window

            swaps.append(
                TableSwapSuggestion(
                    status=SuggestionAnswerStatus.SATISFIED,
                    state=SuggestionValueState.VALUED,
                    strategy=strategy,
                    atomic=atomic,
                    window=window,
                    steps=tuple(steps),
                    statements=tuple(forward),
                    rollback_statements=tuple(reversed(inverse)),
                )
            )
            swap_steps.extend(steps)
            swap_statements.extend(forward)
            rollback_all.extend(reversed(inverse))

        steps = tuple(create_steps + swap_steps)
        statements = tuple(create_statements + swap_statements)
        honoured = {"route", "swap", "copy", "identity"}
        report_reasons = {
            name: "the shadow reshape reports route, swap, copy and identity only"
            for name in requested
            if name not in honoured
        }
        if "native" in report_reasons:
            report_reasons["native"] = (
                "BigQuery has no in-place structural rewrite; the shadow route was taken"
            )
        if "dependents" in report_reasons:
            report_reasons["dependents"] = (
                "no dependent graph was supplied; a BigQuery table rename does not "
                "rewrite views or materialized views, so dependents stay unknown"
            )
        return TableReshapeSuggestion(
            status=SuggestionAnswerStatus.SATISFIED,
            state=SuggestionValueState.VALUED,
            mode=request.mode,
            route=route,
            swaps=tuple(swaps),
            copies=tuple(copies),
            steps=steps,
            statements=statements,
            window=reshape_window,
            rollback_statements=tuple(rollback_all),
            requires_quiesce=True,
            requires_data=True,
            dependents_policy=DependentsPolicy.UNKNOWN,
            property_reports=suggestion_property_reports(requested, honoured, report_reasons),
        )
