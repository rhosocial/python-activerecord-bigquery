# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/change_suggestions.py
"""BigQuery's answers for the four migration change points.

Every answer here is read off the official GoogleSQL DDL reference and the
capability probes this backend already declares. No expression class or SQL
string is invented: an actionable answer reuses existing core statements and
actions, and an unsupported answer is an explicit refusal. The reason for each
refusal is recorded next to the answer and pinned by the tests; no constructor
is handed SQL text assembled by this module.

Each family takes its own frozen request (facts only) and returns the family's
frozen answer carrying ``status`` / ``state``, the ordered chain, a typed
``ChangePointFallback`` alternative and a reason. A request that carries no
change is answered ``satisfied/absent`` -- never refused. A refusal reports,
per property the request carries, why that property cannot be honoured, and
names the alternatives BigQuery does offer by their kind, since what the
formatter spells for each kind is the formatter's business; the wording that says
how to use the kind stays in ``reason``.

Source of the grammar quoted below (transcribed and verified by the existing
capability modules and tests, not re-measured here):
    https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language

* Column reorder: ``ALTER TABLE`` has ADD COLUMN / DROP COLUMN / ALTER COLUMN /
  RENAME COLUMN / SET OPTIONS actions, and ``column_schema`` has no position
  marker (no FIRST / AFTER / BEFORE). Column order is fixed at CREATE time and
  cannot be changed by a statement this dialect can format, so reorder is
  explicitly unsupported.
* Table constraint change: the only constraint lifecycle statements are
  ``ALTER TABLE ... ADD [CONSTRAINT [IF NOT EXISTS] name] FOREIGN KEY ... NOT
  ENFORCED`` and ``ALTER TABLE ... DROP CONSTRAINT [IF EXISTS] name``. Only a
  table-level foreign key is nameable, so only a named foreign key can be
  added or dropped. The existing ``AlterTableStatement``,
  ``AddTableConstraintAction`` and ``DropTableConstraintAction`` nodes format
  exactly those two statements; every other kind is unsupported.
* Table index change: the reference has CREATE SEARCH INDEX / DROP SEARCH INDEX
  / ALTER SEARCH INDEX (and preview AI INDEX), but no plain CREATE INDEX or
  DROP INDEX. Those families are unmodelled by the shared index expressions,
  and the dialect's index probes and formatters refuse plain index DDL by
  name, so an index change is explicitly unsupported.
* Partition scheme change: partitioning is declared at CREATE time through
  ``PARTITION BY`` / ``CLUSTER BY`` and partitions are addressed by decorators;
  there is no statement that alters a table's partitioning scheme, and BigQuery
  has no in-place ALTER of the partition scheme. ``DROP TABLE`` + ``CREATE
  TABLE`` is a destructive rebuild that deletes every row, so it is not offered
  here (the same rule that forbids destructive drop+add chains for column
  reorder). A data-preserving rebuild must be a separate, explicitly authorized
  migration plan; a changed scheme is therefore refused with ``REBUILD`` and
  ``AUTHORISED_PLAN``.
"""

from typing import Any, Mapping

from rhosocial.activerecord.backend.expression import AlterTableStatement
from rhosocial.activerecord.backend.expression.bases import BaseExpression
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    AddTableConstraintAction,
    DropTableConstraintAction,
    TableConstraint,
    TableForeignKeyConstraint,
)
from rhosocial.activerecord.backend.suggestion.definitions.change_plan import (
    ChangePointFallback,
    ChangePointProperty,
    ColumnReorderRequest,
    ColumnReorderSuggestion,
    PartitionSchemeChangeRequest,
    PartitionSchemeChangeSuggestion,
    TableConstraintChangeRequest,
    TableConstraintChangeSuggestion,
    TableIndexChangeRequest,
    TableIndexChangeSuggestion,
    change_point_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.state import (
    SuggestionAnswerStatus,
    SuggestionValueState,
)

__all__ = [
    "BigQueryColumnReorderSuggestionMixin",
    "BigQueryTableConstraintChangeSuggestionMixin",
    "BigQueryTableIndexChangeSuggestionMixin",
    "BigQueryPartitionSchemeChangeSuggestionMixin",
]

#: One immutable default per family: the requests are frozen, so sharing them
#: as parameter defaults is safe and the signatures stay free of a call.
_DEFAULT_COLUMN_REORDER_REQUEST = ColumnReorderRequest()
_DEFAULT_TABLE_CONSTRAINT_CHANGE_REQUEST = TableConstraintChangeRequest()
_DEFAULT_TABLE_INDEX_CHANGE_REQUEST = TableIndexChangeRequest()
_DEFAULT_PARTITION_SCHEME_CHANGE_REQUEST = PartitionSchemeChangeRequest()


def _signature(value: Any) -> Any:
    """Comparable, SQL-free form of a frozen declaration value.

    ``BaseExpression`` has no value equality, so two separately constructed
    constraints have to be compared through their declared parameters. Nested
    expressions are expanded the same way, which keeps the comparison tied to
    the nodes' own data rather than to their identity or to formatted SQL.
    """
    if isinstance(value, BaseExpression):
        items = tuple(sorted((str(k), _signature(v)) for k, v in value.get_params().items()))
        return (type(value).__name__, items)
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(sorted((_signature(item) for item in value), key=repr))
    if isinstance(value, dict):
        return tuple(sorted((str(k), _signature(v)) for k, v in value.items()))
    return value


def _absent(request: Any, suggestion_class: Any) -> Any:
    """Answer ``satisfied/absent``: the request carries no change to apply."""
    return suggestion_class(
        SuggestionAnswerStatus.SATISFIED,
        SuggestionValueState.ABSENT,
        property_reports=change_point_reports(request.requested, request.requested),
    )


def _valued(request: Any, suggestion_class: Any, operations: Any) -> Any:
    """Answer ``satisfied/valued`` with the ordered operation chain."""
    return suggestion_class(
        SuggestionAnswerStatus.SATISFIED,
        SuggestionValueState.VALUED,
        operations=tuple(operations),
        property_reports=change_point_reports(request.requested, request.requested),
    )


def _refuse(
    request: Any,
    suggestion_class: Any,
    reasons: Mapping[str, str],
    *,
    reason: str,
    alternatives: Any,
) -> Any:
    """Answer ``refused/absent`` with typed alternatives and per-property reports.

    Every requested property is reported as not honoured, with the reason the
    caller supplied for it (or a generic one). ``alternatives`` carries
    ``ChangePointFallback`` kinds, so the caller reads which mechanism is open
    to it; the words that spell each kind out stay in ``reason``.
    """
    generic = "BigQuery cannot honour this property for the requested change"
    report_reasons = {}
    for item in request.requested:
        name = item.value if isinstance(item, ChangePointProperty) else str(item)
        report_reasons[name] = reasons.get(name, generic)
    return suggestion_class(
        SuggestionAnswerStatus.REFUSED,
        SuggestionValueState.ABSENT,
        alternatives=tuple(alternatives),
        reason=reason,
        property_reports=change_point_reports(request.requested, (), report_reasons),
    )


class BigQueryColumnReorderSuggestionMixin:
    """Column order is fixed at CREATE time; GoogleSQL has no position clause."""

    def suggest_column_reorder(
        self, request: ColumnReorderRequest = _DEFAULT_COLUMN_REORDER_REQUEST
    ) -> ColumnReorderSuggestion:
        """Refuse a real reorder: neither a statement nor a declaration node exists.

        A request whose old and new order agree (including one that carries no
        order at all) is no change and answers ``satisfied/absent``. A real
        reorder is refused: rebuilding a table to change its column order would
        need the full column declarations and is not a reorder of the existing
        table anyway.
        """
        if request.old_order == request.new_order:
            return _absent(request, ColumnReorderSuggestion)
        return _refuse(
            request,
            ColumnReorderSuggestion,
            {
                "table_name": "there is no reorder statement to target a table with",
                "old_fields": (
                    "the old declarations cannot be restored: there is no position "
                    "clause to restore them into"
                ),
                "new_fields": (
                    "the new order cannot be applied: ALTER TABLE has no FIRST / "
                    "AFTER / BEFORE action"
                ),
            },
            reason=(
                "GoogleSQL has no FIRST / AFTER / BEFORE clause and column order is "
                "fixed at CREATE time, so no statement this dialect renders can "
                "reorder an existing table's columns; the only route is REBUILD - "
                "recreate the table with the new column order"
            ),
            alternatives=(ChangePointFallback.REBUILD,),
        )


class BigQueryTableConstraintChangeSuggestionMixin:
    """Named foreign keys can be added and dropped; nothing else can."""

    def suggest_table_constraint_change(
        self,
        request: TableConstraintChangeRequest = _DEFAULT_TABLE_CONSTRAINT_CHANGE_REQUEST,
    ) -> TableConstraintChangeSuggestion:
        """Return one-action ``ALTER TABLE`` statements for changed named FKs.

        The chain is available only when the request carries real
        ``TableConstraint`` instances with a ``TableForeignKeyConstraint``
        branch, a name, and ``not_enforced=True`` -- the shape the ADD
        production requires. The planner's frozen ``("params", ...)``
        projections are deliberately not decoded: doing so would mean
        reconstructing expression nodes from a snapshot, which is outside this
        contract. Changed names are dropped before new ones are added, and
        every statement carries exactly one action because GoogleSQL permits
        one action per ``ALTER TABLE``.
        """
        old = tuple(request.old_constraints or ())
        new = tuple(request.new_constraints or ())
        if not old and not new:
            return _absent(request, TableConstraintChangeSuggestion)

        candidates = old + new
        if any(not isinstance(item, TableConstraint) for item in candidates):
            return _refuse(
                request,
                TableConstraintChangeSuggestion,
                {
                    "table_name": "the table is not altered: the declarations cannot be rendered",
                    "old_constraints": (
                        "an old constraint is a frozen projection, not a TableConstraint "
                        "declaration"
                    ),
                    "new_constraints": (
                        "a new constraint is a frozen projection, not a TableConstraint "
                        "declaration"
                    ),
                    "old_constraint_declarations": (
                        "the old constraints are frozen projections, not TableConstraint "
                        "declarations"
                    ),
                    "new_constraint_declarations": (
                        "the new constraints are frozen projections, not TableConstraint "
                        "declarations"
                    ),
                },
                reason=(
                    "only live TableConstraint declarations can be rendered; the "
                    "planner's frozen projections are not decoded into expression "
                    "nodes, so the declarations have to be supplied - "
                    "SUPPLY_DECLARATION: declare the constraints as live "
                    "TableConstraint objects"
                ),
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if any(not isinstance(item.branch, TableForeignKeyConstraint) for item in candidates):
            return _refuse(
                request,
                TableConstraintChangeSuggestion,
                {
                    "table_name": (
                        "the table is not altered: the constraint kind has no ADD or "
                        "DROP production"
                    ),
                    "old_constraints": (
                        "an old declaration is not a table-level foreign key, the only "
                        "nameable kind"
                    ),
                    "new_constraints": (
                        "a new declaration is not a table-level foreign key, the only "
                        "nameable kind"
                    ),
                },
                reason=(
                    "GoogleSQL names only a table-level foreign key in ADD / DROP "
                    "CONSTRAINT; another constraint kind cannot be added or dropped, "
                    "so the declaration has to be supplied - SUPPLY_DECLARATION: "
                    "declare the constraint at CREATE time instead"
                ),
                alternatives=(ChangePointFallback.SUPPLY_DECLARATION,),
            )
        if any(not isinstance(item.name, str) or not item.name.strip() for item in candidates):
            return _refuse(
                request,
                TableConstraintChangeSuggestion,
                {
                    "table_name": (
                        "the table is not altered: the constraint has no name to target"
                    ),
                    "old_constraints": "an old foreign key carries no name",
                    "new_constraints": "a new foreign key carries no name",
                },
                reason=(
                    "only a named foreign key can be added or dropped; a constraint "
                    "without a name cannot be targeted, so the missing fact has to be "
                    "named - SUPPLY_FIELD: give the foreign key a name"
                ),
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )
        # NOT ENFORCED is inside the ADD production. Adding a constraint
        # without that marker would format SQL the grammar does not accept.
        if any(item.enforced or not item.not_enforced for item in new):
            return _refuse(
                request,
                TableConstraintChangeSuggestion,
                {
                    "table_name": (
                        "the table is not altered: the ADD production cannot render an "
                        "enforced key"
                    ),
                    "old_constraints": (
                        "the refusal is on the new declarations, so the old ones are "
                        "not rendered"
                    ),
                    "new_constraints": (
                        "a new foreign key is enforced or lacks NOT ENFORCED, which the "
                        "ADD production rejects"
                    ),
                },
                reason=(
                    "the ADD production requires NOT ENFORCED; an enforced declaration "
                    "would render SQL the grammar rejects, and the engine offers the "
                    "other clause for the same intent - OTHER_CLAUSE: declare the "
                    "foreign key NOT ENFORCED"
                ),
                alternatives=(ChangePointFallback.OTHER_CLAUSE,),
            )

        table_name = request.table_name
        if not isinstance(table_name, str) or not table_name.strip():
            return _refuse(
                request,
                TableConstraintChangeSuggestion,
                {
                    "table_name": "the request carries no table name to alter",
                    "old_constraints": "no statement is built until there is a table to alter",
                    "new_constraints": "no statement is built until there is a table to alter",
                },
                reason=(
                    "no table was supplied to alter, so the change point has to carry "
                    "it - SUPPLY_FIELD: set table_name on the change point"
                ),
                alternatives=(ChangePointFallback.SUPPLY_FIELD,),
            )
        table = Table(self, table_name)

        old_by_name = {item.name: item for item in old}
        new_by_name = {item.name: item for item in new}
        chain = []
        for constraint in old:
            kept = new_by_name.get(constraint.name)
            if kept is None or _signature(kept) != _signature(constraint):
                action = DropTableConstraintAction(self, constraint.name, if_exists=True)
                chain.append(AlterTableStatement(self, table, action))
        for constraint in new:
            previous = old_by_name.get(constraint.name)
            if previous is None or _signature(previous) != _signature(constraint):
                action = AddTableConstraintAction(self, constraint)
                chain.append(AlterTableStatement(self, table, action))
        if not chain:
            return _absent(request, TableConstraintChangeSuggestion)
        return _valued(request, TableConstraintChangeSuggestion, chain)


class BigQueryTableIndexChangeSuggestionMixin:
    """BigQuery has no plain index DDL the shared nodes could express."""

    def suggest_table_index_change(
        self, request: TableIndexChangeRequest = _DEFAULT_TABLE_INDEX_CHANGE_REQUEST
    ) -> TableIndexChangeSuggestion:
        """Refuse an index change: only SEARCH / AI INDEX exist, and unmodelled.

        The request names indexes, not search-index declarations, so even the
        family BigQuery does have could not be constructed from it without
        inventing parameters and SQL. A request with no old/new index facts is
        no change and answers ``satisfied/absent``.
        """
        if not request.old_indexes and not request.new_indexes:
            if not request.old_index_declarations and not request.new_index_declarations:
                return _absent(request, TableIndexChangeSuggestion)
        return _refuse(
            request,
            TableIndexChangeSuggestion,
            {
                "table_name": "there is no index statement to target a table with",
                "old_indexes": "no statement exists to drop or alter an old index",
                "new_indexes": "no statement exists to create or alter a new index",
                "old_index_declarations": (
                    "no statement exists to drop or alter an old index declaration"
                ),
                "new_index_declarations": (
                    "no statement exists to create or alter a new index declaration"
                ),
            },
            reason=(
                "BigQuery has only CREATE / DROP / ALTER SEARCH INDEX (and preview AI "
                "INDEX), no plain index DDL, and the shared index nodes model none "
                "of it; the only route is REBUILD - recreate the table with the "
                "columns in CLUSTER BY"
            ),
            alternatives=(ChangePointFallback.REBUILD,),
        )


class BigQueryPartitionSchemeChangeSuggestionMixin:
    """No in-place ALTER exists; a destructive rebuild is never offered."""

    def suggest_partition_scheme_change(
        self,
        request: PartitionSchemeChangeRequest = _DEFAULT_PARTITION_SCHEME_CHANGE_REQUEST,
    ) -> PartitionSchemeChangeSuggestion:
        """Refuse a real scheme change; answer ``absent`` when nothing changed.

        BigQuery has no in-place ALTER of the partition scheme -- partitioning
        is declared at ``CREATE TABLE`` time through ``PARTITION BY`` and no
        statement changes it afterwards. A ``DROP TABLE`` + ``CREATE TABLE``
        pair would rebuild the table with its new scheme but is a destructive
        rebuild that deletes every row, so it is not offered here: the same
        rule that already forbids destructive drop+add chains for column
        reorder. A data-preserving rebuild must be a separate,
        explicitly authorized migration plan, never an automatic answer. A
        request with no change (old and new agree, or neither is supplied) is
        answered ``satisfied/absent``.
        """
        old = request.old_partition
        new = request.new_partition
        old_declaration = request.old_partition_declaration
        new_declaration = request.new_partition_declaration
        if old is None and new is None and old_declaration is None and new_declaration is None:
            return _absent(request, PartitionSchemeChangeSuggestion)
        if _signature(old) == _signature(new) and _signature(old_declaration) == _signature(
            new_declaration
        ):
            return _absent(request, PartitionSchemeChangeSuggestion)
        return _refuse(
            request,
            PartitionSchemeChangeSuggestion,
            {
                "table_name": "there is no in-place scheme statement to target a table with",
                "old_partition": (
                    "no statement exists to rewrite an old partition declaration in place"
                ),
                "new_partition": (
                    "no statement exists to apply a new partition declaration in place"
                ),
                "old_partition_declaration": (
                    "no statement exists to rewrite an old partition declaration in place"
                ),
                "new_partition_declaration": (
                    "no statement exists to apply a new partition declaration in place"
                ),
            },
            reason=(
                "BigQuery cannot change a table's partitioning scheme in place; a "
                "rebuild is destructive and is never offered automatically, so the "
                "change has to be taken outside this statement - a REBUILD under "
                "an AUTHORISED_PLAN: recreate the table with the new partitioning "
                "as a separate, explicitly authorized plan"
            ),
            alternatives=(
                ChangePointFallback.REBUILD,
                ChangePointFallback.AUTHORISED_PLAN,
            ),
        )
