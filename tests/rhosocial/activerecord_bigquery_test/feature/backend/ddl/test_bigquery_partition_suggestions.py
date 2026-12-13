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

from dataclasses import fields, is_dataclass

import pytest
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import DropTableStatement
from rhosocial.activerecord.backend.suggestion import (
    PartitionAddRequest,
    PartitionAddSuggestion,
    PartitionBuildRequest,
    PartitionBuildSuggestion,
    PartitionDropRequest,
    PartitionDropSuggestion,
    PartitionMergeRequest,
    PartitionMergeSuggestion,
    PartitionOperation,
    PartitionProperty,
    PartitionPropertyReport,
    PartitionRemovePartitioningRequest,
    PartitionRemovePartitioningSuggestion,
    PartitionRetentionRequest,
    PartitionRetentionSuggestion,
    PartitionSplitRequest,
    PartitionSplitSuggestion,
    PartitionStrategy,
    PartitionTableDropRequest,
    PartitionTableDropSuggestion,
    PartitionTruncateRequest,
    SuggestionAnswerStatus,
    SuggestionValueState,
    resolve_partition_suggestion,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    PartitionAddSuggestionSupport,
    PartitionAnalyzeSuggestionSupport,
    PartitionAttachSuggestionSupport,
    PartitionBuildSuggestionSupport,
    PartitionCheckSuggestionSupport,
    PartitionCoalesceSuggestionSupport,
    PartitionDetachSuggestionSupport,
    PartitionDropSuggestionSupport,
    PartitionExchangeSuggestionSupport,
    PartitionMergeSuggestionSupport,
    PartitionMoveSuggestionSupport,
    PartitionOptimizeSuggestionSupport,
    PartitionRebuildSuggestionSupport,
    PartitionRemovePartitioningSuggestionSupport,
    PartitionRepairSuggestionSupport,
    PartitionRetentionSuggestionSupport,
    PartitionSplitSuggestionSupport,
    PartitionSubAddSuggestionSupport,
    PartitionSubCoalesceSuggestionSupport,
    PartitionSubDropSuggestionSupport,
    PartitionSubExchangeSuggestionSupport,
    PartitionSubMergeSuggestionSupport,
    PartitionSubMoveSuggestionSupport,
    PartitionSubSplitSuggestionSupport,
    PartitionTableDropSuggestionSupport,
    PartitionTruncateSuggestionSupport,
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

#: The eight operations this backend answers, with their protocol and value.
IMPLEMENTED = [
    ("build", PartitionBuildSuggestionSupport, PartitionBuildSuggestion),
    ("add", PartitionAddSuggestionSupport, PartitionAddSuggestion),
    ("drop", PartitionDropSuggestionSupport, PartitionDropSuggestion),
    ("retention", PartitionRetentionSuggestionSupport, PartitionRetentionSuggestion),
    ("table_drop", PartitionTableDropSuggestionSupport, PartitionTableDropSuggestion),
    (
        "remove_partitioning",
        PartitionRemovePartitioningSuggestionSupport,
        PartitionRemovePartitioningSuggestion,
    ),
    ("split", PartitionSplitSuggestionSupport, PartitionSplitSuggestion),
    ("merge", PartitionMergeSuggestionSupport, PartitionMergeSuggestion),
]

#: The eighteen operations BigQuery does not answer at all.
SKIPPED_PROTOCOLS = (
    PartitionTruncateSuggestionSupport,
    PartitionDetachSuggestionSupport,
    PartitionAttachSuggestionSupport,
    PartitionExchangeSuggestionSupport,
    PartitionCoalesceSuggestionSupport,
    PartitionMoveSuggestionSupport,
    PartitionAnalyzeSuggestionSupport,
    PartitionCheckSuggestionSupport,
    PartitionOptimizeSuggestionSupport,
    PartitionRebuildSuggestionSupport,
    PartitionRepairSuggestionSupport,
    PartitionSubAddSuggestionSupport,
    PartitionSubDropSuggestionSupport,
    PartitionSubSplitSuggestionSupport,
    PartitionSubMergeSuggestionSupport,
    PartitionSubMoveSuggestionSupport,
    PartitionSubExchangeSuggestionSupport,
    PartitionSubCoalesceSuggestionSupport,
)

#: intent, call, protocol, request, value class, expected alternatives.
UNSUPPORTED = [
    (
        "add",
        BigQueryDialect.suggest_partition_add,
        PartitionAddSuggestionSupport,
        PartitionAddRequest(
            PartitionStrategy.RANGE,
            requested=(PartitionProperty.TABLE, PartitionProperty.DEFINITIONS),
        ),
        PartitionAddSuggestion,
        (PartitionOperation.BUILD,),
    ),
    (
        "drop",
        BigQueryDialect.suggest_partition_drop,
        PartitionDropSuggestionSupport,
        PartitionDropRequest(
            PartitionStrategy.RANGE,
            requested=(PartitionProperty.TABLE, PartitionProperty.NAMES),
        ),
        PartitionDropSuggestion,
        (PartitionOperation.BUILD,),
    ),
    (
        "retention",
        BigQueryDialect.suggest_partition_retention,
        PartitionRetentionSuggestionSupport,
        PartitionRetentionRequest(
            PartitionStrategy.RANGE,
            requested=(
                PartitionProperty.STRATEGY,
                PartitionProperty.CUTOFF,
                PartitionProperty.TABLE,
            ),
        ),
        PartitionRetentionSuggestion,
        (PartitionOperation.DROP,),
    ),
    (
        "remove_partitioning",
        BigQueryDialect.suggest_partition_remove_partitioning,
        PartitionRemovePartitioningSuggestionSupport,
        PartitionRemovePartitioningRequest(
            PartitionStrategy.RANGE, requested=(PartitionProperty.TABLE,)
        ),
        PartitionRemovePartitioningSuggestion,
        (PartitionOperation.REBUILD,),
    ),
    (
        "split",
        BigQueryDialect.suggest_partition_split,
        PartitionSplitSuggestionSupport,
        PartitionSplitRequest(
            PartitionStrategy.RANGE,
            requested=(
                PartitionProperty.TABLE,
                PartitionProperty.SOURCE,
                PartitionProperty.TARGET,
            ),
        ),
        PartitionSplitSuggestion,
        (PartitionOperation.BUILD,),
    ),
    (
        "merge",
        BigQueryDialect.suggest_partition_merge,
        PartitionMergeSuggestionSupport,
        PartitionMergeRequest(
            PartitionStrategy.RANGE,
            requested=(
                PartitionProperty.STRATEGY,
                PartitionProperty.TABLE,
                PartitionProperty.SOURCE,
                PartitionProperty.TARGET,
            ),
        ),
        PartitionMergeSuggestion,
        (PartitionOperation.BUILD,),
    ),
]


def _reports(suggestion):
    return suggestion.property_reports


def _names(suggestion):
    return [report.name for report in _reports(suggestion)]


def test_every_implemented_protocol_is_satisfied(dialect):
    for _intent, protocol, _value in IMPLEMENTED:
        assert isinstance(dialect, protocol)


def test_skipped_operations_are_structurally_absent(dialect):
    """No refusal is manufactured for an operation BigQuery never answers."""
    for protocol in SKIPPED_PROTOCOLS:
        assert not isinstance(dialect, protocol)


def test_the_operation_family_has_no_group_method(dialect):
    """The retired family entry point must not come back."""
    assert "suggest_partition_maintenance" not in dir(dialect)


def test_every_value_class_is_a_frozen_five_field_dataclass():
    for _intent, _protocol, value_class in IMPLEMENTED:
        assert is_dataclass(value_class)
        assert value_class.__dataclass_params__.frozen is True
        assert [item.name for item in fields(value_class)] == [
            "status",
            "state",
            "operations",
            "alternatives",
            "property_reports",
        ]


def test_every_implemented_operation_resolves_to_its_value(dialect):
    requests = {
        "build": PartitionBuildRequest(
            PartitionStrategy.EXPRESSION,
            definitions=["DATE(ts)"],
            cluster_keys=["a"],
        ),
        "add": PartitionAddRequest(PartitionStrategy.RANGE),
        "drop": PartitionDropRequest(PartitionStrategy.RANGE),
        "retention": PartitionRetentionRequest(PartitionStrategy.RANGE),
        "table_drop": PartitionTableDropRequest(
            PartitionStrategy.RANGE, table=Table(dialect, "events")
        ),
        "remove_partitioning": PartitionRemovePartitioningRequest(PartitionStrategy.RANGE),
        "split": PartitionSplitRequest(PartitionStrategy.RANGE),
        "merge": PartitionMergeRequest(PartitionStrategy.RANGE),
    }
    for intent, _protocol, value_class in IMPLEMENTED:
        resolution = resolve_partition_suggestion(dialect, requests[intent])
        assert resolution.implemented is True
        assert isinstance(resolution.answer, value_class)


def test_a_skipped_operation_resolves_structurally(dialect):
    resolution = resolve_partition_suggestion(
        dialect, PartitionTruncateRequest(PartitionStrategy.RANGE)
    )
    assert resolution.implemented is False
    assert resolution.answer is None


def test_build_suggests_the_proprietary_partition_clause(dialect):
    request = PartitionBuildRequest(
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
    request = PartitionBuildRequest(PartitionStrategy.EXPRESSION, requested=BUILD_REQUESTED)
    suggestion = dialect.suggest_partition_build(request)
    assert suggestion.status is SuggestionAnswerStatus.REFUSED
    assert suggestion.state is SuggestionValueState.ABSENT
    assert suggestion.alternatives == (PartitionOperation.BUILD,)
    assert all(report.honoured is False for report in _reports(suggestion))
    assert all(report.reason for report in _reports(suggestion))


def test_build_reports_every_requested_property(dialect):
    request = PartitionBuildRequest(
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
    assert suggestion.reports_cover(request.requested)


def test_build_default_request_is_fully_reported(dialect):
    """The default set asks for COUNT too; it is reported and explained."""
    request = PartitionBuildRequest(
        PartitionStrategy.EXPRESSION,
        definitions=["DATE(ts)"],
        cluster_keys=["a"],
    )
    suggestion = dialect.suggest_partition_build(request)
    assert request.requested == (
        PartitionProperty.STRATEGY,
        PartitionProperty.KEYS,
        PartitionProperty.DEFINITIONS,
        PartitionProperty.COUNT,
    )
    assert suggestion.reports_cover(request.requested)
    count = [report for report in _reports(suggestion) if report.name is PartitionProperty.COUNT]
    assert len(count) == 1
    assert count[0].honoured is False
    assert count[0].reason


def test_build_with_clustering_only_honours_the_keys(dialect):
    request = PartitionBuildRequest(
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
    request = PartitionBuildRequest(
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
    request = PartitionBuildRequest(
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
    request = PartitionTableDropRequest(PartitionStrategy.RANGE, table=Table(dialect, "events"))
    suggestion = dialect.suggest_partition_table_drop(request)
    assert suggestion.state is SuggestionValueState.VALUED
    assert len(suggestion.operations) == 1
    assert isinstance(suggestion.operations[0], DropTableStatement)
    assert suggestion.operations[0].to_sql()[0] == "DROP TABLE `events`"
    assert _names(suggestion) == [PartitionProperty.TABLE]
    assert suggestion.property_reports[0].honoured is True
    assert suggestion.property_reports[0].reason == ""


def test_table_drop_without_a_table_is_refused(dialect):
    request = PartitionTableDropRequest(PartitionStrategy.RANGE)
    suggestion = dialect.suggest_partition_table_drop(request)
    assert suggestion.status is SuggestionAnswerStatus.REFUSED
    assert suggestion.state is SuggestionValueState.ABSENT
    assert suggestion.alternatives == (PartitionOperation.TABLE_DROP,)
    assert _names(suggestion) == [PartitionProperty.TABLE]
    report = suggestion.property_reports[0]
    assert report.honoured is False
    assert report.reason


@pytest.mark.parametrize(
    "intent,call,protocol,partition_request,value_class,alternatives",
    UNSUPPORTED,
    ids=[item[0] for item in UNSUPPORTED],
)
def test_unsupported_intents_are_explicit(
    dialect, intent, call, protocol, partition_request, value_class, alternatives
):
    suggestion = call(dialect, partition_request)
    assert isinstance(dialect, protocol)
    assert isinstance(suggestion, value_class)
    assert suggestion.status is SuggestionAnswerStatus.REFUSED
    assert suggestion.state is SuggestionValueState.ABSENT
    assert suggestion.operations == ()
    assert suggestion.alternatives == alternatives
    assert all(isinstance(item, PartitionOperation) for item in suggestion.alternatives)
    assert _names(suggestion) == list(partition_request.requested)
    assert all(isinstance(report, PartitionPropertyReport) for report in _reports(suggestion))
    assert all(report.honoured is False for report in _reports(suggestion))
    assert all(report.reason for report in _reports(suggestion))
    assert suggestion.reports_cover(partition_request.requested)
