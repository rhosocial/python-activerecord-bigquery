# tests/rhosocial/activerecord_bigquery_test/feature/backend/introspection/test_cli_backend_commands.py
"""The CLI's command registry, query branch and named-* adapters.

These are offline checks: no emulator, no credentials. The introspection
suite already covers the family handlers against fake introspectors; this
file covers the surface added beside them -- the command names and parser
choices, the query command's SQL-source and sync/async branches, and the
adapters that wire the shared named-* helpers to this backend.

Every test here would pass with the backend unable to reach BigQuery at all,
which is the point: parsing and dispatch are the CLI's own contract, and a
network being down must not be needed to check them.
"""

import argparse
import sys

import pytest

from rhosocial.activerecord.backend.impl.bigquery.cli import (
    COMMAND_NAMES,
    get_handler,
)
from rhosocial.activerecord.backend.impl.bigquery.cli import introspect as cli_introspect
from rhosocial.activerecord.backend.impl.bigquery.cli import register_commands

#: The commands that are neither ``info`` nor an introspection family.
SQL_COMMANDS = [
    "query",
    "status",
    "named-expression",
    "named-procedure",
    "named-procedure-graph",
    "named-migration",
    "named-connection",
    "partition",
]


def _parser():
    """The parser ``__main__`` builds, without touching ``sys.argv``."""
    parser = argparse.ArgumentParser(prog="rhosocial-activerecord-bigquery")
    subparsers = parser.add_subparsers(dest="command")
    register_commands(subparsers)
    return parser, subparsers


def _query_args(**overrides):
    """The attributes ``query.handle`` reads, with sane defaults."""
    values = dict(
        sql="SELECT 1",
        file=None,
        output="json",
        rich_ascii=False,
        log_level="INFO",
        is_async=False,
    )
    values.update(overrides)
    return argparse.Namespace(**values)


class _Result:
    """The shape ``query.handle`` displays: rows, a count and a duration."""

    def __init__(self, data=None, affected_rows=1, duration=0.01):
        self.data = data if data is not None else [{"x": 1}]
        self.affected_rows = affected_rows
        self.duration = duration


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def test_command_names_match_the_parser_choices():
    _, subparsers = _parser()
    assert set(subparsers.choices) == set(COMMAND_NAMES)


def test_the_registry_lists_the_sql_commands_and_every_family():
    assert set(COMMAND_NAMES) == set(SQL_COMMANDS) | {"info"} | set(cli_introspect.INTROSPECT_TYPES)
    # Nine own commands plus the fifteen families: 24 in all.
    assert len(COMMAND_NAMES) == 24
    # The ordering contract: the connection-free report first, the SQL-facing
    # commands next (status after query, partition after the named-* ones), the
    # introspection families afterwards.
    assert COMMAND_NAMES[:3] == ["info", "query", "status"]
    assert COMMAND_NAMES[1:9] == SQL_COMMANDS
    assert COMMAND_NAMES[9:] == cli_introspect.INTROSPECT_TYPES


def test_get_handler_routes_the_sql_commands():
    for name in SQL_COMMANDS:
        handler = get_handler(name)
        assert callable(handler)
        assert handler.__module__.endswith(name.replace("-", "_"))


# ---------------------------------------------------------------------------
# The async spelling
# ---------------------------------------------------------------------------


def test_async_flag_sets_is_async():
    parser, _ = _parser()
    args = parser.parse_args(["tables", "--async", "--dataset", "my_dataset"])
    assert args.is_async is True


def test_the_historical_use_async_spelling_sets_the_same_flag():
    parser, _ = _parser()
    args = parser.parse_args(["tables", "--use-async", "--dataset", "my_dataset"])
    assert args.is_async is True


def test_sync_is_the_default():
    parser, _ = _parser()
    args = parser.parse_args(["tables", "--dataset", "my_dataset"])
    assert args.is_async is False


@pytest.mark.parametrize(
    "command",
    [
        "query",
        "status",
        "named-expression",
        "named-procedure",
        "named-procedure-graph",
        "named-migration",
    ],
)
def test_each_connection_command_accepts_the_async_flag(command):
    parser, _ = _parser()
    argv = [command, "--async"]
    if command not in ("query", "status"):
        argv.insert(1, "myapp.commands")
    args = parser.parse_args(argv)
    assert args.is_async is True


def test_named_connection_parser_builds_and_describes_itself():
    parser, _ = _parser()
    args = parser.parse_args(["named-connection", "--list", "myapp.connections"])
    assert args.list_connections is True


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------


def test_query_without_any_sql_exits_one(monkeypatch, capsys):
    from rhosocial.activerecord.backend.impl.bigquery.cli import query

    class _TTY:
        def isatty(self):
            return True

    monkeypatch.setattr(sys, "stdin", _TTY())
    with pytest.raises(SystemExit) as exc_info:
        query.handle(_query_args(sql=None))
    assert exc_info.value.code == 1
    assert "No SQL query provided" in capsys.readouterr().err


def test_query_accepts_a_multi_statement_script(monkeypatch):
    """BigQuery runs scripts as one job; there is no single-statement check."""
    from rhosocial.activerecord.backend.impl.bigquery.cli import query

    executed = []

    class _Backend:
        def __init__(self, connection_config):
            self._client = None

        def connect(self):
            self._client = object()

        def execute(self, sql):
            executed.append(sql)
            return _Result()

        def disconnect(self):
            self._client = None

    monkeypatch.setattr(query, "BigQueryBackend", _Backend)
    monkeypatch.setattr(query, "resolve_connection_config_from_args", lambda args: None)

    script = "CREATE TEMP TABLE t AS SELECT 1 AS x; SELECT x FROM t"
    query.handle(_query_args(sql=script))

    assert executed == [script]


def test_query_runs_the_sync_backend_by_default(monkeypatch):
    from rhosocial.activerecord.backend.impl.bigquery.cli import query

    calls = []

    class _Backend:
        def __init__(self, connection_config):
            self._client = None

        def connect(self):
            self._client = object()
            calls.append("sync-connect")

        def execute(self, sql):
            calls.append("sync-execute")
            return _Result()

        def disconnect(self):
            self._client = None
            calls.append("sync-disconnect")

    monkeypatch.setattr(query, "BigQueryBackend", _Backend)
    monkeypatch.setattr(query, "resolve_connection_config_from_args", lambda args: None)

    query.handle(_query_args())

    assert calls == ["sync-connect", "sync-execute", "sync-disconnect"]


def test_query_runs_the_async_backend_when_asked(monkeypatch):
    from rhosocial.activerecord.backend.impl.bigquery.cli import query

    calls = []

    class _Backend:
        def __init__(self, connection_config):
            self._client = None

        async def connect(self):
            self._client = object()
            calls.append("async-connect")

        async def execute(self, sql):
            calls.append("async-execute")
            return _Result()

        async def disconnect(self):
            self._client = None
            calls.append("async-disconnect")

    monkeypatch.setattr(query, "AsyncBigQueryBackend", _Backend)
    monkeypatch.setattr(query, "resolve_connection_config_from_args", lambda args: None)

    query.handle(_query_args(is_async=True))

    assert calls == ["async-connect", "async-execute", "async-disconnect"]


def test_query_reads_sql_from_a_file(tmp_path, monkeypatch):
    from rhosocial.activerecord.backend.impl.bigquery.cli import query

    executed = []

    class _Backend:
        def __init__(self, connection_config):
            self._client = None

        def connect(self):
            self._client = object()

        def execute(self, sql):
            executed.append(sql)
            return _Result()

        def disconnect(self):
            self._client = None

    sql_file = tmp_path / "query.sql"
    sql_file.write_text("SELECT 2", encoding="utf-8")

    monkeypatch.setattr(query, "BigQueryBackend", _Backend)
    monkeypatch.setattr(query, "resolve_connection_config_from_args", lambda args: None)

    query.handle(_query_args(sql=None, file=str(sql_file)))

    assert executed == ["SELECT 2"]


# ---------------------------------------------------------------------------
# The named-* adapters
# ---------------------------------------------------------------------------


def test_named_migration_async_factory_is_unconnected(monkeypatch):
    """Core connects the async backend; the adapter must not connect it first."""
    from rhosocial.activerecord.backend.migration import cli as migration_cli

    from rhosocial.activerecord.backend.impl.bigquery.cli import named_migration
    from rhosocial.activerecord.backend.impl.bigquery.config import (
        BigQueryConnectionConfig,
    )

    captured = {}

    def fake_handle(args, provider, **kwargs):
        captured.update(kwargs)
        captured["backend"] = kwargs["backend_async_factory"]()

    monkeypatch.setattr(migration_cli, "handle_named_migration", fake_handle)
    monkeypatch.setattr(
        named_migration,
        "resolve_connection_config_from_args",
        lambda args: BigQueryConnectionConfig(project="test", dataset="ds"),
    )

    named_migration.handle(
        argparse.Namespace(
            qualified_name="myapp.migrations.v1.CreateUsers",
            output="json",
            rich_ascii=False,
            is_async=True,
        )
    )

    async_backend = captured["backend"]
    assert type(async_backend).__name__ == "AsyncBigQueryBackend"
    assert async_backend._client is None
    assert callable(captured["disconnect_async"])


def test_named_connection_describes_a_named_config(tmp_path, monkeypatch, capsys):
    from rhosocial.activerecord.backend.impl.bigquery.cli import named_connection

    module = tmp_path / "bq_named_conns.py"
    module.write_text(
        "from rhosocial.activerecord.backend.impl.bigquery.config import "
        "BigQueryConnectionConfig\n\n"
        "def prod(project='my-project', dataset='analytics'):\n"
        "    return BigQueryConnectionConfig(project=project, dataset=dataset)\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    parser, _ = _parser()
    args = parser.parse_args(
        [
            "named-connection",
            "--describe",
            "bq_named_conns.prod",
            "--param",
            "dataset=staging",
        ]
    )
    named_connection.handle(args)

    out = capsys.readouterr().out
    assert "dataset" in out
    assert "staging" in out


def test_named_connection_wins_over_explicit_flags(monkeypatch):
    from types import SimpleNamespace

    from rhosocial.activerecord.backend.impl.bigquery.cli import connection
    from rhosocial.activerecord.backend.impl.bigquery.config import (
        BigQueryConnectionConfig,
    )

    resolved = []
    named_config = BigQueryConnectionConfig(project="named-project", dataset="named")

    class _Resolver:
        def __init__(self, name):
            self.name = name

        def load(self):
            return self

        def resolve(self, params):
            resolved.append(params)
            return named_config

    monkeypatch.setattr(
        "rhosocial.activerecord.backend.named_connection.NamedConnectionResolver",
        _Resolver,
    )

    args = SimpleNamespace(
        named_connection="myapp.connections.prod",
        connection_params=["dataset=override"],
        project="explicit-project",
        dataset="explicit",
        location=None,
        credentials_path=None,
        credentials_json=None,
        api_endpoint=None,
    )

    config = connection.resolve_connection_config_from_args(args)

    assert config is named_config
    assert resolved == [{"dataset": "override"}]
    assert config.project == "named-project"
