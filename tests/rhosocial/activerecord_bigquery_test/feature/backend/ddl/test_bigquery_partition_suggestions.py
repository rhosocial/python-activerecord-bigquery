# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_bigquery_partition_suggestions.py
"""BigQuery's eight partition-lifecycle suggestions.

BigQuery declares partitioning once at CREATE time and has no partition-level
DDL, so only ``build`` (the table-level PARTITION BY/CLUSTER BY clause) and
``table_drop`` (DROP TABLE) have a real mechanism. The other six report the
explicit ``False`` state instead of silence, each with a reason and the
alternative mechanisms BigQuery does offer.

Every answer also reports, per property the request asked about, whether it was
honoured. The requested sets below are the properties each intent's request
carries; a property that was not requested is never reported as a refusal.

The closed vocabularies are enums: a request's ``strategy`` is a
``PartitionStrategy``, its ``requested`` and every report's ``name`` are
``PartitionProperty`` members, and a refusal's ``alternatives`` are
``PartitionFallback`` kinds rather than free prose. The prose that used to live
in ``alternatives`` moved into ``reason``, so it is asserted below instead.
"""

import pytest
from rhosocial.activerecord.backend.expression.statements import DropTableStatement
from rhosocial.activerecord.backend.suggestion import PartitionRequest
from rhosocial.activerecord.backend.suggestion.definitions import (
    PartitionFallback,
    PartitionProperty,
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
        "table_alter",
        "suggest_partition_table_alter",
        PartitionTableAlterSuggestionSupport,
        (PartitionProperty.TABLE, PartitionProperty.STRATEGY),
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

#: The fallback kind each refusal names, beside the prose migrated into reason.
EXPECTED_FALLBACKS = {
    "add": (PartitionFallback.DML, "INSERT the rows"),
    "drop": (PartitionFallback.DML, "DELETE the rows in the partition"),
    "retention": (PartitionFallback.TABLE_OPTION, "partition_expiration_days"),
    "table_alter": (PartitionFallback.REBUILD, "recreated with the new partitioning"),
    "split": (PartitionFallback.WRITE_SEPARATE_TABLES, "separate tables per range"),
    "merge": (PartitionFallback.CREATE_OR_REPLACE, "CREATE OR REPLACE TABLE"),
}


def _unsupported_request(intent, requested):
    return getattr(PartitionRequest, f"for_{intent}")(None, requested=requested)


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
    request = PartitionRequest.for_build(
        None,
        cluster_keys=["a", "b"],
        definitions=["DATE(ts)"],
        requested=BUILD_REQUESTED,
    )
    suggestion = dialect.suggest_partition_build(request)
    assert len(suggestion.operations) == 1
    assert isinstance(suggestion.operations[0], BigQueryTablePartitionByClause)
    assert suggestion.operations[0].to_sql()[0] == " PARTITION BY DATE(ts) CLUSTER BY a, b"


def test_build_without_plan_data_is_declined(dialect):
    request = PartitionRequest.for_build(None, requested=BUILD_REQUESTED)
    suggestion = dialect.suggest_partition_build(request)
    assert suggestion.operations is False
    assert suggestion.reason
    assert all(report.honoured is False for report in _reports(suggestion))
    assert all(report.reason for report in _reports(suggestion))


def test_build_reports_every_requested_property(dialect):
    request = PartitionRequest.for_build(
        None,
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
    request = PartitionRequest.for_build(None, cluster_keys=["a"], requested=BUILD_REQUESTED)
    suggestion = dialect.suggest_partition_build(request)
    assert len(suggestion.operations) == 1
    honoured = {report.name for report in _reports(suggestion) if report.honoured}
    assert honoured == {PartitionProperty.KEYS}
    refused = [report for report in _reports(suggestion) if not report.honoured]
    assert {report.name for report in refused} == {
        PartitionProperty.STRATEGY,
        PartitionProperty.DEFINITIONS,
    }
    assert all(report.reason for report in refused)


def test_build_with_a_partition_expression_only_refuses_the_keys(dialect):
    request = PartitionRequest.for_build(None, definitions=["DATE(ts)"], requested=BUILD_REQUESTED)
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
        None, keys=["a", "b"], definitions=["DATE(ts)"], requested=BUILD_REQUESTED
    )
    suggestion = dialect.suggest_partition_build(request)
    assert len(suggestion.operations) == 1
    assert suggestion.operations[0].to_sql()[0] == " PARTITION BY DATE(ts)"
    refused = [report for report in _reports(suggestion) if not report.honoured]
    assert [report.name for report in refused] == [PartitionProperty.KEYS]
    assert refused[0].reason


def test_table_drop_suggests_drop_table(dialect):
    request = PartitionRequest.for_table_drop(None, table="events")
    suggestion = dialect.suggest_partition_table_drop(request)
    assert len(suggestion.operations) == 1
    assert isinstance(suggestion.operations[0], DropTableStatement)
    assert suggestion.operations[0].to_sql()[0] == "DROP TABLE `events`"
    assert _names(suggestion) == [PartitionProperty.TABLE]
    assert suggestion.property_reports[0].honoured is True
    assert suggestion.property_reports[0].reason == ""


def test_table_drop_without_a_table_is_declined(dialect):
    request = PartitionRequest.for_table_drop(None)
    suggestion = dialect.suggest_partition_table_drop(request)
    assert suggestion.operations is False
    assert suggestion.reason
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
def test_a_refusal_names_a_typed_fallback_and_keeps_its_prose(
    dialect, intent, method, protocol, requested
):
    """A fallback kind answers *what* mechanism; the reason answers *how*.

    The prose that used to spell the alternative in ``alternatives`` moved into
    ``reason`` when the field became a tuple of kinds, so both halves are
    asserted: the kind is a ``PartitionFallback`` member and the wording that
    was dropped is still readable.
    """
    suggestion = getattr(dialect, method)(_unsupported_request(intent, requested))
    expected_kind, expected_prose = EXPECTED_FALLBACKS[intent]
    assert suggestion.alternatives == (expected_kind,)
    assert isinstance(expected_kind, PartitionFallback)
    assert expected_prose in suggestion.reason


@pytest.mark.parametrize(
    "intent,method,protocol,requested", UNSUPPORTED, ids=[u[0] for u in UNSUPPORTED]
)
def test_no_intent_is_silently_no_action(dialect, intent, method, protocol, requested):
    request = _unsupported_request(intent, requested)
    assert getattr(dialect, method)(request).operations is not None


@pytest.mark.parametrize(
    "intent,method,protocol,requested", UNSUPPORTED, ids=[u[0] for u in UNSUPPORTED]
)
def test_no_unrequested_property_is_reported(dialect, intent, method, protocol, requested):
    suggestion = getattr(dialect, method)(_unsupported_request(intent, requested))
    reported = [report.name for report in _reports(suggestion)]
    assert len(reported) == len(set(reported))
    assert set(reported) == set(requested)
