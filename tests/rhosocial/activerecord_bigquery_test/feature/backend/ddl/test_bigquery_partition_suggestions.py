# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_bigquery_partition_suggestions.py
"""BigQuery's eight partition-lifecycle suggestions.

BigQuery declares partitioning once at CREATE time and has no partition-level
DDL, so only ``build`` (the table-level PARTITION BY/CLUSTER BY clause) and
``table_drop`` (DROP TABLE) have a real mechanism. The other six report the
explicit ``False`` state instead of silence, each with a reason and the
alternative mechanisms BigQuery does offer.

Every answer also reports, per requested plan property, whether it was
honoured. The requested sets below are the properties each intent's plan
carries; a property that was not requested is never reported as a refusal.
"""

import pytest
from rhosocial.activerecord.backend.expression.statements import DropTableStatement
from rhosocial.activerecord.backend.suggestion.definitions import (
    PartitionPropertyReport,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    PartitionAddSuggestionSupport,
    PartitionBuildSuggestionSupport,
    PartitionDropSuggestionSupport,
    PartitionMergeSuggestionSupport,
    PartitionRetentionSuggestionSupport,
    PartitionSplitSuggestionSupport,
    PartitionTableAlterSuggestionSupport,
    PartitionTableDropSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.expression import (
    BigQueryTablePartitionByClause,
)


@pytest.fixture
def dialect():
    return BigQueryDialect()


#: intent, method, protocol, the plan properties that intent requests.
UNSUPPORTED = [
    ("add", "suggest_partition_add", PartitionAddSuggestionSupport, ("table", "definitions")),
    ("drop", "suggest_partition_drop", PartitionDropSuggestionSupport, ("table", "names")),
    (
        "retention",
        "suggest_partition_retention",
        PartitionRetentionSuggestionSupport,
        ("strategy", "cutoff", "table"),
    ),
    (
        "table_alter",
        "suggest_partition_table_alter",
        PartitionTableAlterSuggestionSupport,
        ("table", "strategy"),
    ),
    (
        "split",
        "suggest_partition_split",
        PartitionSplitSuggestionSupport,
        ("table", "source", "target"),
    ),
    ("merge", "suggest_partition_merge", PartitionMergeSuggestionSupport, ("strategy",)),
]


def _reports(suggestion):
    return suggestion.property_reports


def _names(suggestion):
    return [report.name for report in _reports(suggestion)]


def test_every_protocol_is_satisfied(dialect):
    for protocol in (
        PartitionBuildSuggestionSupport,
        PartitionAddSuggestionSupport,
        PartitionDropSuggestionSupport,
        PartitionRetentionSuggestionSupport,
        PartitionTableDropSuggestionSupport,
        PartitionTableAlterSuggestionSupport,
        PartitionSplitSuggestionSupport,
        PartitionMergeSuggestionSupport,
    ):
        assert isinstance(dialect, protocol)


def test_build_suggests_the_proprietary_partition_clause(dialect):
    suggestion = dialect.suggest_partition_build(
        None, {"partition_expression": "DATE(ts)", "cluster_by": ["a", "b"]}
    )
    assert len(suggestion.operations) == 1
    assert isinstance(suggestion.operations[0], BigQueryTablePartitionByClause)
    assert suggestion.operations[0].to_sql()[0] == " PARTITION BY DATE(ts) CLUSTER BY a, b"


def test_build_without_plan_data_is_declined(dialect):
    suggestion = dialect.suggest_partition_build(None, {})
    assert suggestion.operations is False
    assert suggestion.reason
    assert all(report.honoured is False for report in _reports(suggestion))
    assert all(report.reason for report in _reports(suggestion))


def test_build_reports_every_requested_property(dialect):
    suggestion = dialect.suggest_partition_build(
        None, {"partition_expression": "DATE(ts)", "cluster_by": ["a", "b"]}
    )
    assert _names(suggestion) == ["strategy", "keys", "definitions"]
    assert all(isinstance(report, PartitionPropertyReport) for report in _reports(suggestion))
    assert all(report.honoured for report in _reports(suggestion))
    assert all(report.reason == "" for report in _reports(suggestion))


def test_build_with_clustering_only_honours_the_keys(dialect):
    suggestion = dialect.suggest_partition_build(None, {"cluster_by": ["a"]})
    assert len(suggestion.operations) == 1
    honoured = {report.name for report in _reports(suggestion) if report.honoured}
    assert honoured == {"keys"}
    refused = [report for report in _reports(suggestion) if not report.honoured]
    assert {report.name for report in refused} == {"strategy", "definitions"}
    assert all(report.reason for report in refused)


def test_build_with_a_partition_expression_only_refuses_the_keys(dialect):
    suggestion = dialect.suggest_partition_build(None, {"partition_expression": "DATE(ts)"})
    honoured = {report.name for report in _reports(suggestion) if report.honoured}
    assert honoured == {"strategy", "definitions"}
    refused = [report for report in _reports(suggestion) if not report.honoured]
    assert [report.name for report in refused] == ["keys"]
    assert refused[0].reason


def test_table_drop_suggests_drop_table(dialect):
    suggestion = dialect.suggest_partition_table_drop(None, {"table": "events"})
    assert len(suggestion.operations) == 1
    assert isinstance(suggestion.operations[0], DropTableStatement)
    assert suggestion.operations[0].to_sql()[0] == "DROP TABLE `events`"
    assert _names(suggestion) == ["table"]
    assert suggestion.property_reports[0].honoured is True
    assert suggestion.property_reports[0].reason == ""


def test_table_drop_without_a_table_is_declined(dialect):
    suggestion = dialect.suggest_partition_table_drop(None, {})
    assert suggestion.operations is False
    assert suggestion.reason
    assert _names(suggestion) == ["table"]
    report = suggestion.property_reports[0]
    assert report.honoured is False
    assert report.reason


@pytest.mark.parametrize(
    "intent,method,protocol,requested", UNSUPPORTED, ids=[u[0] for u in UNSUPPORTED]
)
def test_unsupported_intents_are_explicit(dialect, intent, method, protocol, requested):
    suggestion = getattr(dialect, method)(None, None)
    assert isinstance(dialect, protocol)
    assert suggestion.operations is False
    assert suggestion.reason
    assert suggestion.alternatives
    assert _names(suggestion) == list(requested)
    assert all(isinstance(report, PartitionPropertyReport) for report in _reports(suggestion))
    assert all(report.honoured is False for report in _reports(suggestion))
    assert all(report.reason for report in _reports(suggestion))


@pytest.mark.parametrize(
    "intent,method,protocol,requested", UNSUPPORTED, ids=[u[0] for u in UNSUPPORTED]
)
def test_no_intent_is_silently_no_action(dialect, intent, method, protocol, requested):
    assert getattr(dialect, method)(None, None).operations is not None


@pytest.mark.parametrize(
    "intent,method,protocol,requested", UNSUPPORTED, ids=[u[0] for u in UNSUPPORTED]
)
def test_no_unrequested_property_is_reported(dialect, intent, method, protocol, requested):
    suggestion = getattr(dialect, method)(None, None)
    reported = [report.name for report in _reports(suggestion)]
    assert len(reported) == len(set(reported))
    assert set(reported) == set(requested)
