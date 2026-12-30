# src/rhosocial/activerecord/backend/impl/bigquery/examples/partition_maintenance_regression.py
"""Offline regression walkthrough for BigQuery's table-lifecycle suggestions.

No Google Cloud project is needed: the dialect is constructed directly, and
every answer printed here comes from the suggestion layer itself.  A CREATE
TABLE / DROP TABLE plan is the backend's *decision* -- which steps, in which
order, with which warnings -- and that decision is the same whether or not a
project is reachable.

The table-lifecycle section prints, for one CREATE and one DROP:

* every step's role, target and formatted SQL, in execution order;
* the failure policy and the non-blocking advisories (BigQuery DDL is a job,
  not a table transaction, so a multi-step chain warns instead of promising a
  rollback);
* the generated-key answer -- BigQuery generates keys client-side, so there is
  no prelude object;
* what happened to each sequence on DROP (BigQuery has no sequence object, so
  the step is named but carries no statement);
* where a partition appears in the plan -- table-level only, never a child
  step;
* where foreign keys sit -- BigQuery carries them on the table statement, so
  they are not deferred to a trailing step;
* the alternatives and reason a refused answer reports.

Run it as a module::

    python -m rhosocial.activerecord.backend.impl.bigquery.examples.partition_maintenance_regression

There is no ``--apply``: this script is offline-only, and it never pretends to
have reached BigQuery.
"""

from __future__ import annotations

import argparse
from enum import Enum
from typing import Optional, Sequence

from rhosocial.activerecord.backend.dialect.mixins.ddl_sequence import SequenceMixin
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import (
    TableConstraint,
    TableForeignKeyConstraint,
)
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.suggestion import (
    CommentShape,
    ConstraintKind,
    ConstraintShape,
    CreateTableProperty,
    CreateTableRequest,
    DropTableProperty,
    DropTableRequest,
    GeneratedKeyRequest,
    IndexShape,
    PartitionBuildRequest,
    PartitionDropRequest,
    PartitionProperty,
    PartitionStrategy,
    PartitionTableDropRequest,
    PrimaryKeyShape,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

#: The table every offline plan is created for.
TABLE = "events"


def _dialect() -> BigQueryDialect:
    return BigQueryDialect()


def _table(dialect) -> Table:
    return Table(dialect, TABLE)


def _sql(statement) -> str:
    """Format one expression and show its parameters only when it has any."""
    text, params = statement.to_sql()
    return text if not params else f"{text}  -- params={tuple(params)}"


def _print_steps(answer) -> None:
    """Print the ordered plan: role, target and statement per step."""
    if not answer.steps:
        print("  steps: <none> (the flat statement list is the whole answer)")
        return
    for position, step in enumerate(answer.steps, 1):
        target = f" target={step.target}" if step.target else ""
        if step.statement is None:
            statement = "<no statement: the consumer materialises it>"
        else:
            statement = _sql(step.statement)
        print(f"  {position}. {step.role.value}{target}: {statement}")
    print("  step_roles: " + " -> ".join(role.value for role in answer.step_roles))


def _print_reports(answer) -> None:
    for report in answer.property_reports:
        mark = "honoured" if report.honoured else "refused"
        reason = f" -- {report.reason}" if report.reason else ""
        print(f"  property {report.name}: {mark}{reason}")


def _alternative_word(item) -> str:
    """The enum member's value, or the item itself when it is already a word."""
    return item.value if isinstance(item, Enum) else str(item)


def _print_alternative_words(alternatives) -> None:
    if alternatives:
        words = ", ".join(_alternative_word(item) for item in alternatives)
        print(f"  alternatives: {words}")


def _print_alternatives(answer) -> None:
    _print_alternative_words(answer.alternatives)
    if answer.reason:
        print(f"  reason: {answer.reason}")


def _print_answer(label: str, answer) -> None:
    """Print the fields both table-lifecycle answers share."""
    print(f"\n[{label}]")
    print(f"  status={answer.status.value} state={answer.state.value}")
    print(f"  inline={answer.inline} transactional_ddl={answer.transactional_ddl}")
    print(f"  failure_policy={answer.failure_policy.value}")
    advisories = ", ".join(item.value for item in answer.advisories) or "<none>"
    print(f"  advisories: {advisories}")
    _print_alternatives(answer)
    _print_reports(answer)


def _print_generated_key(answer) -> None:
    key = answer.generated_key
    if key is None:
        print("  generated key: <not asked>")
        return
    print(
        f"  generated key: mechanism={key.mechanism.value} origin={key.origin.value} "
        f"action={key.action.value}"
    )
    prelude = [step for step in answer.steps if step.role.value == "generated_key_object"]
    if prelude:
        print(f"  generated-key prelude: {_sql(prelude[0].statement)}")
    else:
        print(
            "  generated-key prelude: <none> -- BigQuery generates the key "
            "client-side; no object precedes the table"
        )


def _partition_child_count(answer) -> int:
    return sum(1 for step in answer.steps if step.role.value == "partition_child")


def _print_partition(answer) -> None:
    children = _partition_child_count(answer)
    print(f"  partition child steps: {children}")
    for report in answer.property_reports:
        if str(report.name) == "partition":
            mark = "honoured" if report.honoured else "refused"
            reason = f" -- {report.reason}" if report.reason else ""
            print(f"  partition property: {mark}{reason}")


def _create_walkthrough(dialect) -> None:
    """One CREATE TABLE request that asks for every plan-bearing fact."""
    request = CreateTableRequest(
        table=_table(dialect),
        primary_key=PrimaryKeyShape(columns=("id",), integer=True, database_generated=False),
        indexes=(IndexShape(name="ix_events_created", columns=("created_at",)),),
        constraints=(
            ConstraintShape(kind=ConstraintKind.PRIMARY_KEY, name="pk_events", columns=("id",)),
            ConstraintShape(
                kind=ConstraintKind.FOREIGN_KEY,
                name="fk_events_user",
                columns=("user_id",),
                declaration=TableConstraint(
                    dialect,
                    branch=TableForeignKeyConstraint(
                        dialect,
                        columns=["user_id"],
                        references=(Table(dialect, "users"), ["id"]),
                    ),
                    name="fk_events_user",
                ),
            ),
        ),
        comments=CommentShape(
            table=True,
            columns=("created_at",),
            table_text="events",
            column_texts=("when the event happened",),
        ),
        partition=PartitionBuildRequest(
            PartitionStrategy.RANGE,
            definitions=("DATE_TRUNC(created_at, MONTH)",),
            cluster_keys=("id",),
        ),
        generated_key=GeneratedKeyRequest(default_type=IntegerType()),
        requested=(
            CreateTableProperty.TABLE,
            CreateTableProperty.PARTITION,
            CreateTableProperty.GENERATED_KEY,
        ),
    )
    answer = dialect.suggest_create_table(request)
    _print_answer("create events", answer)
    _print_steps(answer)
    _print_generated_key(answer)
    _print_partition(answer)
    print(
        "  foreign keys: defers_foreign_keys="
        f"{dialect.defers_foreign_keys}; BigQuery carries them on the "
        "CREATE TABLE statement, so no trailing CONSTRAINT step is planned"
    )


def _drop_walkthrough(dialect) -> None:
    """DROP is the reverse of CREATE: dependents, table, then sequences."""
    answer = dialect.suggest_drop_table(
        DropTableRequest(
            table=_table(dialect),
            inbound_foreign_keys=("order_items.order_id",),
            owned_sequences=("events_id_seq",),
            external_sequences=("events_audit_seq",),
            requested=(
                DropTableProperty.TABLE,
                DropTableProperty.DEPENDENTS,
                DropTableProperty.SEQUENCE,
            ),
        )
    )
    _print_answer("drop events", answer)
    _print_steps(answer)
    print("  owned_sequences: " + (", ".join(answer.owned_sequences) or "<none>"))
    print("  external_sequences: " + (", ".join(answer.external_sequences) or "<none>"))
    for name, disposition in answer.sequence_dispositions:
        print(f"  sequence {name}: {disposition.value}")


def _refusal_walkthrough(dialect) -> None:
    """A request without a Table reference is refused, not guessed at."""
    created = dialect.suggest_create_table(
        CreateTableRequest(requested=(CreateTableProperty.TABLE,))
    )
    _print_answer("create without a table reference", created)
    dropped = dialect.suggest_drop_table(DropTableRequest(requested=(DropTableProperty.TABLE,)))
    _print_answer("drop without a table reference", dropped)


def _print_partition_answer(label: str, answer) -> None:
    print(f"\n[{label}] status={answer.status.value} state={answer.state.value}")
    operations = answer.operations
    if not operations:
        print("  operations: <none>")
    for operation in operations:
        print(f"  SQL: {_sql(operation)}")
    _print_alternative_words(answer.alternatives)
    for report in answer.property_reports:
        mark = "honoured" if report.honoured else "refused"
        reason = f" -- {report.reason}" if report.reason else ""
        print(f"  property {report.name}: {mark}{reason}")


def _partition_snapshot(dialect) -> None:
    """Ask three partition intents; only the table drop is ordinary DDL here."""
    _print_partition_answer(
        "partition build",
        dialect.suggest_partition_build(
            PartitionBuildRequest(
                PartitionStrategy.RANGE,
                definitions=("DATE_TRUNC(created_at, MONTH)",),
                cluster_keys=("id",),
                requested=(
                    PartitionProperty.STRATEGY,
                    PartitionProperty.KEYS,
                    PartitionProperty.DEFINITIONS,
                ),
            )
        ),
    )
    _print_partition_answer(
        "partition drop",
        dialect.suggest_partition_drop(
            PartitionDropRequest(
                PartitionStrategy.RANGE,
                table=_table(dialect),
                names=("p2026_01",),
                requested=(PartitionProperty.TABLE, PartitionProperty.NAMES),
            )
        ),
    )
    _print_partition_answer(
        "partition table drop",
        dialect.suggest_partition_table_drop(
            PartitionTableDropRequest(PartitionStrategy.RANGE, table=_table(dialect))
        ),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args(argv)
    dialect = _dialect()
    print(f"dialect: {dialect.name}")
    print(f"table partitioning: {dialect.supports_table_partitioning()}")
    sequences = isinstance(dialect, SequenceMixin) and dialect.supports_sequence()
    print(f"sequence object: {sequences}")
    _partition_snapshot(dialect)
    _create_walkthrough(dialect)
    _drop_walkthrough(dialect)
    _refusal_walkthrough(dialect)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
