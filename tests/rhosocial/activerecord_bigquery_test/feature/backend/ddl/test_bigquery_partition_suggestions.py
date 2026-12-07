# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_bigquery_partition_suggestions.py
"""BigQuery's partition-lifecycle suggestions, one operation per protocol.

BigQuery declares partitioning once at CREATE time and has no partition-level
DDL, so only ``build`` (the table-level PARTITION BY / CLUSTER BY clause) and
``table_drop`` (DROP TABLE) carry a real mechanism. The other operations this
backend answers for are explicit refusals: ``refused`` + ``absent`` + a
non-empty tuple of ``PartitionOperation`` alternatives. The remaining
operations are structurally absent -- the dialect does not implement their
protocols at all -- and that absence is asserted too, so a refusal and a
missing decision point cannot be confused.

Every refusal reports, per property the request asked about, whether it was
honoured and why not. A property the caller never asked about is never
reported.
"""

import pytest
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import DropTableStatement
from rhosocial.activerecord.backend.suggestion import (
    CreateTableRequest,
    DropTableRequest,
    PartitionOperation,
    PartitionProperty,
    PartitionPropertyReport,
    PartitionRequest,
    PartitionStrategy,
    SuggestionAnswerStatus,
    SuggestionValueState,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    CreateTableSuggestionSupport,
    DropTableSuggestionSupport,
    PartitionAddSuggestionSupport,
    PartitionBuildSuggestionSupport,
    PartitionCoalesceSuggestionSupport,
    PartitionDropSuggestionSupport,
    PartitionExchangeSuggestionSupport,
    PartitionMergeSuggestionSupport,
    PartitionRemovePartitioningSuggestionSupport,
    PartitionRetentionSuggestionSupport,
    PartitionSplitSuggestionSupport,
    PartitionTableDropSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.expression import (
    BigQueryTablePartitionByClause,
)


@pytest.fixture
def dialect():
    return BigQueryDialect()


#: The build request asks for exactly the properties the clause can honour.
BUILD_REQUESTED = (
    PartitionProperty.STRATEGY,
    PartitionProperty.KEYS,
    PartitionProperty.DEFINITIONS,
)

#: intent, method, protocol, the request properties that intent asks about.
UNSUPPORTED = [
    (
        "add",
        "suggest_partition_add",
        PartitionAddSuggestionSupport,
        (PartitionProperty.TABLE, PartitionProperty.DEFINITIONS),
    ),
    (
        "drop",
        "suggest_partition_drop",
        PartitionDropSuggestionSupport,
        (PartitionProperty.TABLE, PartitionProperty.NAMES),
    ),
    (
        "retention",
        "suggest_partition_retention",
        PartitionRetentionSuggestionSupport,
        (PartitionProperty.STRATEGY, PartitionProperty.CUTOFF, PartitionProperty.TABLE),
    ),
    (
        "remove_partitioning",
        "suggest_partition_remove_partitioning",
        PartitionRemovePartitioningSuggestionSupport,
        (PartitionProperty.TABLE,),
    ),
    (
        "split",
        "suggest_partition_split",
        PartitionSplitSuggestionSupport,
        (PartitionProperty.TABLE, PartitionProperty.SOURCE, PartitionProperty.TARGET),
    ),
    (
        "merge",
        "suggest_partition_merge",
        PartitionMergeSuggestionSupport,
        (PartitionProperty.STRATEGY,),
    ),
]


def _unsupported_request(intent, requested):
    return getattr(PartitionRequest, f"for_{intent}")(
        PartitionStrategy.RANGE, requested=requested
    )


def _reports(suggestion):
    return suggestion.property_reports


def _names(suggestion):
    return [report.name for report in _reports(suggestion)]


def test_every_implemented_protocol_is_satisfied(dialect):
    for protocol in (
        CreateTableSuggestionSupport,
        DropTableSuggestionSupport,
        PartitionBuildSuggestionSupport,
        PartitionAddSuggestionSupport,
        PartitionDropSuggestionSupport,
        PartitionRetentionSuggestionSupport,
        PartitionTableDropSuggestionSupport,
        PartitionRemovePartitioningSuggestionSupport,
        PartitionSplitSuggestionSupport,
        PartitionMergeSuggestionSupport,
    ):
        assert isinstance(dialect, protocol)


def test_unsupported_operations_are_structurally_absent(dialect):
    """No refusal is manufactured for an operation BigQuery never answers."""
    for protocol in (
        PartitionCoalesceSuggestionSupport,
        PartitionExchangeSuggestionSupport,
    ):
        assert not isinstance(dialect, protocol)


def test_create_table_absorbs_a_table_reference(dialect):
    answer = dialect.suggest_create_table(
        CreateTableRequest(
            table=Table(dialect, "events"), requested=(PartitionProperty.TABLE,)
        )
    )
    assert answer.status is SuggestionAnswerStatus.SATISFIED
    assert answer.state is SuggestionValueState.ABSORBED
    assert answer.inline is True
    assert answer.transactional_ddl is False


def test_create_table_needs_a_table_reference(dialect):
    answer = dialect.suggest_create_table(
        CreateTableRequest(requested=(PartitionProperty.TABLE,))
    )
    assert answer.status is SuggestionAnswerStatus.REFUSED
    assert answer.state is SuggestionValueState.ABSENT
    assert answer.property_reports[0].honoured is False


def test_drop_table_renders_one_statement(dialect):
    answer = dialect.suggest_drop_table(
        DropTableRequest(
            table=Table(dialect, "events"), requested=(PartitionProperty.TABLE,)
        )
    )
    assert answer.state is SuggestionValueState.VALUED
    assert len(answer.statements) == 1
    assert isinstance(answer.statements[0], DropTableStatement)
    assert answer.statements[0].to_sql()[0] == "DROP TABLE `events`"


def test_build_suggests_the_proprietary_partition_clause(dialect):
    request = PartitionRequest.for_build(
        PartitionStrategy.EXPRESSION,
        cluster_keys=["a", "b"],
        definitions=["DATE(ts)"],
        requested=BUILD_REQUESTED,
    )
    suggestion = dialect.suggest_partition_build(request)
    assert suggestion.state is SuggestionValueState.VALUED
    assert len(suggestion.operations) == 1
    assert isinstance(suggestion.operations[0], BigQueryTablePartitionByClause)
    assert suggestion.operations[0].to_sql()[0] == " PARTITION BY DATE(ts) CLUSTER BY a, b"


def test_build_without_plan_data_is_refused(dialect):
    request = PartitionRequest.for_build(
        PartitionStrategy.EXPRESSION, requested=BUILD_REQUESTED
    )
    suggestion = dialect.suggest_partition_build(request)
    assert suggestion.status is SuggestionAnswerStatus.REFUSED
    assert suggestion.state is SuggestionValueState.ABSENT
    assert suggestion.alternatives == (PartitionOperation.BUILD,)
    assert all(report.honoured is False for report in _reports(suggestion))
    assert all(report.reason for report in _reports(suggestion))


def test_build_reports_every_requested_property(dialect):
    request = PartitionRequest.for_build(
        PartitionStrategy.EXPRESSION,
        cluster_keys=["a", "b"],
        definitions=["DATE(ts)"],
        requested=BUILD_REQUESTED,
    )
    suggestion = dialect.suggest_partition_build(request)
    assert _names(suggestion) == [
        PartitionProperty.STRATEGY,
        PartitionProperty.KEYS,
        PartitionProperty.DEFINITIONS,
    ]
    assert all(isinstance(report, PartitionPropertyReport) for report in _reports(suggestion))
    assert all(report.honoured for report in _reports(suggestion))
    assert all(report.reason == "" for report in _reports(suggestion))


def test_build_with_clustering_only_honours_the_keys(dialect):
    request = PartitionRequest.for_build(
        PartitionStrategy.EXPRESSION, cluster_keys=["a"], requested=BUILD_REQUESTED
    )
    suggestion = dialect.suggest_partition_build(request)
    assert suggestion.state is SuggestionValueState.VALUED
    honoured = {report.name for report in _reports(suggestion) if report.honoured}
    assert honoured == {PartitionProperty.KEYS}
    refused = [report for report in _reports(suggestion) if not report.honoured]
    assert {report.name for report in refused} == {
        PartitionProperty.STRATEGY,
        PartitionProperty.DEFINITIONS,
    }
    assert all(report.reason for report in refused)


def test_build_with_a_partition_expression_only_refuses_the_keys(dialect):
    request = PartitionRequest.for_build(
        PartitionStrategy.EXPRESSION,
        definitions=["DATE(ts)"],
        requested=BUILD_REQUESTED,
    )
    suggestion = dialect.suggest_partition_build(request)
    honoured = {report.name for report in _reports(suggestion) if report.honoured}
    assert honoured == {PartitionProperty.STRATEGY, PartitionProperty.DEFINITIONS}
    refused = [report for report in _reports(suggestion) if not report.honoured]
    assert [report.name for report in refused] == [PartitionProperty.KEYS]
    assert refused[0].reason


def test_build_reads_clustering_from_cluster_keys_only(dialect):
    """``keys`` addresses the partitioning columns, not the CLUSTER BY list.

    BigQuery's clause takes the two lists separately, so a request that carries
    only ``keys`` has declared no clustering columns and the ``keys`` property
    stays unhonoured instead of being read off the wrong field.
    """
    request = PartitionRequest.for_build(
        PartitionStrategy.EXPRESSION,
        keys=["a", "b"],
        definitions=["DATE(ts)"],
        requested=BUILD_REQUESTED,
    )
    suggestion = dialect.suggest_partition_build(request)
    assert len(suggestion.operations) == 1
    assert suggestion.operations[0].to_sql()[0] == " PARTITION BY DATE(ts)"
    refused = [report for report in _reports(suggestion) if not report.honoured]
    assert [report.name for report in refused] == [PartitionProperty.KEYS]
    assert refused[0].reason


def test_table_drop_suggests_drop_table(dialect):
    request = PartitionRequest.for_table_drop(
        PartitionStrategy.RANGE, table=Table(dialect, "events")
    )
    suggestion = dialect.suggest_partition_table_drop(request)
    assert suggestion.state is SuggestionValueState.VALUED
    assert len(suggestion.operations) == 1
    assert isinstance(suggestion.operations[0], DropTableStatement)
    assert suggestion.operations[0].to_sql()[0] == "DROP TABLE `events`"
    assert _names(suggestion) == [PartitionProperty.TABLE]
    assert suggestion.property_reports[0].honoured is True
    assert suggestion.property_reports[0].reason == ""


def test_table_drop_without_a_table_is_refused(dialect):
    request = PartitionRequest.for_table_drop(PartitionStrategy.RANGE)
    suggestion = dialect.suggest_partition_table_drop(request)
    assert suggestion.status is SuggestionAnswerStatus.REFUSED
    assert suggestion.state is SuggestionValueState.ABSENT
    assert suggestion.alternatives == (PartitionOperation.TABLE_DROP,)
    assert _names(suggestion) == [PartitionProperty.TABLE]
    report = suggestion.property_reports[0]
    assert report.honoured is False
    assert report.reason


@pytest.mark.parametrize(
    "intent,method,protocol,requested", UNSUPPORTED, ids=[u[0] for u in UNSUPPORTED]
)
def test_unsupported_intents_are_explicit(dialect, intent, method, protocol, requested):
    suggestion = getattr(dialect, method)(_unsupported_request(intent, requested))
    assert isinstance(dialect, protocol)
    assert suggestion.status is SuggestionAnswerStatus.REFUSED
    assert suggestion.state is SuggestionValueState.ABSENT
    assert suggestion.operations == ()
    assert suggestion.alternatives
    assert all(
        isinstance(item, PartitionOperation) for item in suggestion.alternatives
    )
    assert _names(suggestion) == list(requested)
    assert all(isinstance(report, PartitionPropertyReport) for report in _reports(suggestion))
    assert all(report.honoured is False for report in _reports(suggestion))
    assert all(report.reason for report in _reports(suggestion))


@pytest.mark.parametrize(
    "intent,method,protocol,requested", UNSUPPORTED, ids=[u[0] for u in UNSUPPORTED]
)
def test_no_intent_is_silently_no_action(dialect, intent, method, protocol, requested):
    suggestion = getattr(dialect, method)(_unsupported_request(intent, requested))
    assert suggestion.state is not SuggestionValueState.ABSENT or suggestion.status is (
        SuggestionAnswerStatus.REFUSED
    )


@pytest.mark.parametrize(
    "intent,method,protocol,requested", UNSUPPORTED, ids=[u[0] for u in UNSUPPORTED]
)
def test_no_unrequested_property_is_reported(dialect, intent, method, protocol, requested):
    suggestion = getattr(dialect, method)(_unsupported_request(intent, requested))
    reported = [report.name for report in _reports(suggestion)]
    assert len(reported) == len(set(reported))
    assert set(reported) == set(requested)
