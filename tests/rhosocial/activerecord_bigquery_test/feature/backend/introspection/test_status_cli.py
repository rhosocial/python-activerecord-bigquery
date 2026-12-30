# tests/rhosocial/activerecord_bigquery_test/feature/backend/introspection/test_status_cli.py
"""The status family: the library's eight answers and the CLI's five types.

No connection and no emulator: a stub executor returns the rows the two
regional aggregates would return, and a stub backend supplies the three
attributes the introspectors read (``config``, ``dialect`` and a main
``introspector``). What is measured here is the part a live project cannot
make deterministic -- the statement shapes, the row-to-object parsing, the
overview composition, and the CLI's dispatch, formats and JSON shape.

The SQL is checked for the region qualifier the dialect already produces
rather than executed. There is no BigQuery project available to run it
against, so the documented column names are the contract these fixtures
encode:

* JOBS_BY_PROJECT https://cloud.google.com/bigquery/docs/information-schema-jobs
* TABLE_STORAGE https://cloud.google.com/bigquery/docs/information-schema-table-storage
"""

import argparse
import json
from datetime import datetime, timezone

import pytest

from rhosocial.activerecord.backend.impl.bigquery.cli import status as status_cli
from rhosocial.activerecord.backend.impl.bigquery.config import (
    BigQueryConnectionConfig,
)
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.introspection import (
    AsyncBigQueryIntrospector,
    BigQueryIntrospector,
)

#: The documented ``SCHEMATA`` answer used for the dataset listing.
_DATASET_ROWS = [
    {
        "catalog_name": "my-project",
        "schema_name": "analytics",
        "schema_owner": None,
        "creation_time": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "last_modified_time": datetime(2026, 2, 1, tzinfo=timezone.utc),
        "location": "us",
        "ddl": "CREATE SCHEMA analytics",
        "default_collation_name": None,
        "sync_status": None,
    }
]


class _RowsExecutor:
    """Answer the three statements by the view each one selects."""

    def __init__(self, rows=None):
        self.calls = []
        self.rows = rows or {}

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        for view, rows in self.rows.items():
            if view in sql:
                return list(rows)
        return []


class _AsyncRowsExecutor(_RowsExecutor):
    """The async twin of :class:`_RowsExecutor`."""

    async def execute(self, sql, params=()):
        self.calls.append((sql, params))
        for view, rows in self.rows.items():
            if view in sql:
                return list(rows)
        return []


def _executor_rows():
    """The documented answers for one project with recent activity."""
    return {
        "JOBS_BY_PROJECT": [
            {
                "job_count": 3,
                "total_bytes_processed": 1048576,
                "total_slot_ms": 2500,
            }
        ],
        "TABLE_STORAGE": [
            {
                "total_logical_bytes": 4096,
                "active_logical_bytes": 3072,
            }
        ],
        "SCHEMATA": _DATASET_ROWS,
    }


class _StubBackend:
    """The sync backend surface the status introspectors read."""

    def __init__(self, config=None, rows=None):
        self.config = config or BigQueryConnectionConfig(
            project="my-project", dataset="my_dataset", location="us"
        )
        self.dialect = BigQueryDialect()
        self._version = (3, 0, 0)
        self._client = None
        self._executor = _RowsExecutor(rows or _executor_rows())
        self._introspector = BigQueryIntrospector(self, self._executor)

    @property
    def introspector(self):
        return self._introspector

    def connect(self):
        self._client = object()

    def disconnect(self):
        self._client = None

    def get_server_version(self):
        return self._version


class _AsyncStubBackend:
    """The async backend surface the async introspector reads."""

    def __init__(self, config=None, rows=None):
        self.config = config or BigQueryConnectionConfig(
            project="my-project", dataset="my_dataset", location="us"
        )
        self.dialect = BigQueryDialect()
        self._version = (3, 0, 0)
        self._client = None
        self._executor = _AsyncRowsExecutor(rows or _executor_rows())
        self._introspector = AsyncBigQueryIntrospector(self, self._executor)

    @property
    def introspector(self):
        return self._introspector

    async def connect(self):
        self._client = object()

    async def disconnect(self):
        self._client = None

    def get_server_version(self):
        return self._version


def _status_args(**overrides):
    """The attributes ``status.handle`` reads, with sane defaults."""
    values = dict(output="json", rich_ascii=False, is_async=False, type="all", verbose=0)
    values.update(overrides)
    return argparse.Namespace(**values)


@pytest.fixture
def sync_backend():
    return _StubBackend()


@pytest.fixture
def async_backend():
    return _AsyncStubBackend()


# ---------------------------------------------------------------------------
# Configuration, session and connection: the client-side half
# ---------------------------------------------------------------------------


def test_configuration_reports_client_settings_not_server_variables(sync_backend):
    items = sync_backend.introspector.status.list_configuration()
    assert [item.name for item in items] == [
        "project",
        "dataset",
        "location",
        "api_endpoint",
    ]
    assert items[0].value == "my-project"
    assert items[1].value == "my_dataset"
    assert items[2].value == "us"
    assert items[3].value is None
    for item in items:
        assert item.extra["server_variable"] is False
        assert "exposes no server variables" in item.description


def test_configuration_filtering_is_category_aware(sync_backend):
    from rhosocial.activerecord.backend.introspection.status import StatusCategory

    assert sync_backend.introspector.status.list_configuration(StatusCategory.CONFIGURATION)
    assert sync_backend.introspector.status.list_configuration(StatusCategory.PERFORMANCE) == []


def test_session_names_the_project_and_dataset(sync_backend):
    session = sync_backend.introspector.status.get_session_info()
    assert session.user is None
    assert session.database == "my-project"
    assert session.schema == "my_dataset"
    assert session.extra["location"] == "us"
    assert "IAM" in session.extra["authentication"]


def test_connection_info_says_the_concept_does_not_apply(sync_backend):
    info = sync_backend.introspector.status.get_connection_info()
    assert info.active_count is None
    assert info.max_connections is None
    assert info.extra["serverless"] is True
    assert "does not apply" in info.extra["note"]


# ---------------------------------------------------------------------------
# Performance: the JOBS_BY_PROJECT aggregate
# ---------------------------------------------------------------------------


def test_performance_reads_the_region_qualified_jobs_view(sync_backend):
    items = sync_backend.introspector.status.list_performance_metrics()
    assert [item.name for item in items] == [
        "job_count",
        "total_bytes_processed",
        "total_slot_ms",
    ]
    assert [item.value for item in items] == [3, 1048576, 2500]
    sql, params = sync_backend._executor.calls[0]
    assert "`region-us`.INFORMATION_SCHEMA.JOBS_BY_PROJECT" in sql
    assert "creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR)" in sql
    assert params == ()
    assert items[0].extra["region_defaulted"] is False
    assert items[1].unit == "bytes"
    assert items[2].unit == "milliseconds"


def test_performance_defaults_to_region_us_and_records_the_default():
    backend = _StubBackend(
        config=BigQueryConnectionConfig(project="my-project", dataset="my_dataset")
    )
    items = backend.introspector.status.list_performance_metrics()
    assert "`region-us`.INFORMATION_SCHEMA.JOBS_BY_PROJECT" in (backend._executor.calls[0][0])
    assert items[0].extra["region_defaulted"] is True


def test_performance_tolerates_the_documented_tuple_shape():
    class _TupleExecutor(_RowsExecutor):
        def execute(self, sql, params=()):
            self.calls.append((sql, params))
            if "JOBS_BY_PROJECT" in sql:
                return [(2, 2048, 100)]
            return []

    backend = _StubBackend()
    backend._executor = _TupleExecutor()
    backend._introspector = BigQueryIntrospector(backend, backend._executor)
    items = backend.introspector.status.list_performance_metrics()
    assert [item.value for item in items] == [2, 2048, 100]


# ---------------------------------------------------------------------------
# Storage: the TABLE_STORAGE aggregate
# ---------------------------------------------------------------------------


def test_storage_reports_total_and_active_logical_bytes(sync_backend):
    storage = sync_backend.introspector.status.get_storage_info()
    assert storage.total_size_bytes == 4096
    assert storage.data_size_bytes == 3072
    assert storage.extra["region"] == "region-us"
    assert storage.extra["logical"] is True
    sql, params = sync_backend._executor.calls[0]
    assert "`region-us`.INFORMATION_SCHEMA.TABLE_STORAGE" in sql
    assert params == ()


def test_storage_without_a_location_is_empty_with_the_reason():
    backend = _StubBackend(
        config=BigQueryConnectionConfig(project="my-project", dataset="my_dataset")
    )
    storage = backend.introspector.status.get_storage_info()
    assert storage.total_size_bytes is None
    assert storage.data_size_bytes is None
    assert "no location configured" in storage.extra["reason"]
    # The only call is the SCHEMATA read made by the fixture; no TABLE_STORAGE
    # statement is issued when its region cannot be named.
    assert backend._executor.calls == []


def test_storage_failure_is_empty_with_the_reason():
    from rhosocial.activerecord.backend.errors import DatabaseError

    class _FailingExecutor(_RowsExecutor):
        def execute(self, sql, params=()):
            raise DatabaseError("permission denied")

    backend = _StubBackend()
    backend._executor = _FailingExecutor()
    backend._introspector = BigQueryIntrospector(backend, backend._executor)
    storage = backend.introspector.status.get_storage_info()
    assert storage.total_size_bytes is None
    assert "permission denied" in storage.extra["reason"]


# ---------------------------------------------------------------------------
# Databases and users
# ---------------------------------------------------------------------------


def test_databases_map_dataset_metadata_into_the_brief_shape(sync_backend):
    databases = sync_backend.introspector.status.list_databases()
    assert len(databases) == 1
    database = databases[0]
    assert database.name == "analytics"
    assert database.owner is None
    assert database.extra["catalog_name"] == "my-project"
    assert database.extra["location"] == "us"
    assert database.extra["creation_time"] == "2026-01-01T00:00:00+00:00"
    assert database.extra["ddl"] == "CREATE SCHEMA analytics"


def test_users_is_empty_because_bigquery_users_are_iam_identities(sync_backend):
    assert sync_backend.introspector.status.list_users() == []


# ---------------------------------------------------------------------------
# The overview
# ---------------------------------------------------------------------------


def test_overview_combines_every_family(sync_backend):
    overview = sync_backend.introspector.status.get_overview()
    assert overview.server_version == "3.0.0"
    assert overview.server_vendor == "BigQuery"
    assert overview.server_name == "my-project"
    assert [item.name for item in overview.configuration] == [
        "project",
        "dataset",
        "location",
        "api_endpoint",
    ]
    assert [item.name for item in overview.performance] == [
        "job_count",
        "total_bytes_processed",
        "total_slot_ms",
    ]
    assert overview.storage.total_size_bytes == 4096
    assert overview.databases[0].name == "analytics"
    assert overview.users == []
    assert overview.session.database == "my-project"
    assert overview.connections.extra["serverless"] is True
    assert overview.extra["serverless"] is True


def test_overview_dict_is_json_shaped(sync_backend):
    payload = sync_backend.introspector.status.get_overview().to_dict()
    for key in (
        "server_version",
        "server_vendor",
        "session",
        "configuration",
        "performance",
        "connections",
        "storage",
        "databases",
        "users",
        "extra",
    ):
        assert key in payload
    assert "job_count" in {item["name"] for item in payload["performance"]}


# ---------------------------------------------------------------------------
# The async twin
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_async_status_answers_the_same_questions(async_backend):
    status = async_backend.introspector.status
    overview = await status.get_overview()
    assert overview.server_version == "3.0.0"
    assert [item.value for item in overview.performance] == [3, 1048576, 2500]
    assert overview.storage.total_size_bytes == 4096
    assert overview.databases[0].name == "analytics"
    assert await status.list_users() == []
    assert await status.list_configuration() == overview.configuration


# ---------------------------------------------------------------------------
# The CLI: parser, dispatch and the five output shapes
# ---------------------------------------------------------------------------


def test_status_parser_defaults_to_all():
    parser = argparse.ArgumentParser(prog="rhosocial-activerecord-bigquery")
    subparsers = parser.add_subparsers(dest="command")
    status_cli.create_parser(subparsers)
    args = parser.parse_args(["status"])
    assert args.type == "all"
    assert args.is_async is False


def test_status_parser_accepts_the_five_types():
    parser = argparse.ArgumentParser(prog="rhosocial-activerecord-bigquery")
    subparsers = parser.add_subparsers(dest="command")
    status_cli.create_parser(subparsers)
    for status_type in ("all", "config", "performance", "storage", "databases"):
        args = parser.parse_args(["status", status_type])
        assert args.type == status_type


@pytest.mark.parametrize("status_type", ["config", "performance", "storage", "databases"])
def test_each_status_type_prints_a_json_list(status_type, monkeypatch, capsys):
    backend = _StubBackend()
    monkeypatch.setattr(status_cli, "_create_backend", lambda args, is_async: backend)

    status_cli.handle(_status_args(type=status_type))

    payload = json.loads(capsys.readouterr().out)
    assert isinstance(payload, list)
    assert payload


def test_all_type_prints_the_nested_overview(monkeypatch, capsys):
    backend = _StubBackend()
    monkeypatch.setattr(status_cli, "_create_backend", lambda args, is_async: backend)

    status_cli.handle(_status_args(type="all"))

    payload = json.loads(capsys.readouterr().out)
    assert payload["server_vendor"] == "BigQuery"
    assert payload["storage"]["total_size_bytes"] == 4096
    assert payload["databases"][0]["name"] == "analytics"


@pytest.mark.parametrize("output_format", ["csv", "tsv"])
def test_all_type_falls_back_to_json_for_flat_formats(output_format, monkeypatch, capsys):
    backend = _StubBackend()
    monkeypatch.setattr(status_cli, "_create_backend", lambda args, is_async: backend)

    status_cli.handle(_status_args(type="all", output=output_format))

    payload = json.loads(capsys.readouterr().out)
    assert payload["performance"][0]["name"] == "job_count"


def test_status_dispatches_to_the_sync_backend(monkeypatch, capsys):
    calls = []

    def _create(args, is_async):
        calls.append(is_async)
        return _StubBackend()

    monkeypatch.setattr(status_cli, "_create_backend", _create)
    status_cli.handle(_status_args(type="all"))

    assert calls == [False]
    assert json.loads(capsys.readouterr().out)["server_vendor"] == "BigQuery"


def test_status_dispatches_to_the_async_backend(monkeypatch, capsys):
    calls = []

    def _create(args, is_async):
        calls.append(is_async)
        return _AsyncStubBackend()

    monkeypatch.setattr(status_cli, "_create_backend", _create)
    status_cli.handle(_status_args(type="all", is_async=True))

    assert calls == [True]
    assert json.loads(capsys.readouterr().out)["server_vendor"] == "BigQuery"
