# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_table_lifecycle_plan.py
"""BigQuery's CREATE TABLE / DROP TABLE plans: roles, order, advisories.

Offline only: the dialect is built directly and no connection is opened.
"""

from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.suggestion import (
    CommentShape,
    CreateTableProperty,
    CreateTableRequest,
    DropTableProperty,
    DropTableRequest,
    FailurePolicy,
    GeneratedKeyRequest,
    GeneratedMechanism,
    IndexShape,
    PartitionBuildRequest,
    PartitionStrategy,
    SequenceDisposition,
    TableAdvisory,
    TableStepRole,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect


def _dialect():
    return BigQueryDialect()


def _table(dialect):
    return Table(dialect, "events")


class TestCreatePlan:
    def test_plain_request_keeps_the_historical_answer(self):
        dialect = _dialect()
        answer = dialect.suggest_create_table(CreateTableRequest(table=_table(dialect)))
        assert answer.state.value == "absorbed"
        assert answer.inline is True
        assert answer.steps == ()
        assert answer.statements == ()

    def test_table_comment_is_inline_and_adds_no_step(self):
        dialect = _dialect()
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect),
                comments=CommentShape(table=True, table_text="events"),
            )
        )
        assert answer.layout.inline_comment is True
        assert answer.step_roles == (TableStepRole.TABLE,)
        assert answer.inline is True

    def test_index_shape_is_a_named_step_without_a_statement(self):
        dialect = _dialect()
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect),
                indexes=(IndexShape(name="ix_events_id", columns=("id",)),),
            )
        )
        assert answer.step_roles == (TableStepRole.TABLE, TableStepRole.INDEX)
        assert answer.steps[-1].statement is None
        assert answer.inline is False
        # The chain is job-based, so it warns instead of promising a rollback.
        assert answer.failure_policy is FailurePolicy.STOP_AND_REPORT
        assert TableAdvisory.NON_TRANSACTIONAL_CHAIN in answer.advisories

    def test_partition_is_table_level_only(self):
        dialect = _dialect()
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect),
                partition=PartitionBuildRequest(PartitionStrategy.RANGE),
                requested=(CreateTableProperty.PARTITION,),
            )
        )
        assert TableStepRole.PARTITION_CHILD not in answer.step_roles
        assert answer.step_roles == (TableStepRole.TABLE,)
        assert answer.property_reports[0].honoured is True

    def test_client_key_needs_no_prelude(self):
        dialect = _dialect()
        answer = dialect.suggest_create_table(
            CreateTableRequest(
                table=_table(dialect),
                generated_key=GeneratedKeyRequest(default_type=IntegerType()),
            )
        )
        assert answer.generated_key.mechanism is GeneratedMechanism.CLIENT
        assert answer.step_roles == (TableStepRole.TABLE,)


class TestDropPlan:
    def test_plain_request_keeps_the_historical_answer(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(DropTableRequest(table=_table(dialect)))
        assert answer.state.value == "valued"
        assert answer.inline is True
        assert answer.steps == ()
        assert len(answer.statements) == 1

    def test_drop_is_the_reverse_of_create(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect),
                inbound_foreign_keys=("order_items.order_id",),
                external_sequences=("events_audit_seq",),
            )
        )
        assert answer.step_roles == (
            TableStepRole.DEPENDENT_CONSTRAINT,
            TableStepRole.TABLE,
            TableStepRole.SEQUENCE,
        )
        assert answer.steps[0].target == "order_items.order_id"
        assert answer.steps[-1].target == "events_audit_seq"
        assert answer.inline is False

    def test_dependent_constraint_is_materialised_by_name(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect),
                inbound_foreign_keys=("order_items.order_id",),
            )
        )
        assert answer.steps[0].statement.to_sql() == (
            "ALTER TABLE `order_items` DROP CONSTRAINT `order_id`",
            (),
        )

    def test_sequence_dispositions_and_placeholder_drop(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect),
                owned_sequences=("events_id_seq",),
                external_sequences=("events_audit_seq",),
            )
        )
        # No sequence object exists on BigQuery; the engine drops neither.
        assert answer.sequence_dispositions == (
            ("events_id_seq", SequenceDisposition.KEPT),
            ("events_audit_seq", SequenceDisposition.EXTERNAL_OWNER),
        )
        assert answer.step_roles == (
            TableStepRole.TABLE,
            TableStepRole.SEQUENCE,
        )
        assert answer.steps[-1].statement is None

    def test_partition_flag_is_honoured(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect),
                partitioned=True,
                requested=(DropTableProperty.PARTITION,),
            )
        )
        assert answer.property_reports[0].honoured is True


class TestAdvisory:
    def test_job_chain_still_runs_and_warns(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(
            DropTableRequest(
                table=_table(dialect),
                inbound_foreign_keys=("order_items.order_id",),
                external_sequences=("events_audit_seq",),
            )
        )
        assert answer.status.value == "satisfied"
        assert answer.state.value == "valued"
        assert answer.transactional_ddl is False
        assert answer.failure_policy is FailurePolicy.STOP_AND_REPORT
        assert TableAdvisory.NON_TRANSACTIONAL_CHAIN in answer.advisories
        assert TableAdvisory.EXTERNAL_INTERFERENCE in answer.advisories
        assert TableAdvisory.NO_SUCCESS_GUARANTEE in answer.advisories
        assert answer.statements

    def test_single_statement_has_no_advisory(self):
        dialect = _dialect()
        answer = dialect.suggest_drop_table(DropTableRequest(table=_table(dialect)))
        assert answer.failure_policy is FailurePolicy.SINGLE_STATEMENT
        assert answer.advisories == ()
