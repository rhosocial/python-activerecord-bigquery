# tests/rhosocial/activerecord_bigquery_test/feature/backend/introspection/test_cli_partition.py
"""The ``partition`` command group: registration, arguments, and the honest path.

No connection and no emulator: a plan is rendered from the dialect alone, so
the end-to-end cases run ``--dry-run``, which opens nothing, and the live ones
stop at a stand-in backend that records what it was asked. What is measured
here is the part a live project cannot make deterministic -- that the group is
registered and every intent parses, that the flags land on core's request
through core's own destinations, that the destructive intents carry ``--yes``
and refuse without it, and that each intent gets the backend's answer rather
than a CLI-side judgement: ``build`` renders the ``PARTITION BY`` /
``CLUSTER BY`` clause, ``table_drop`` renders ``DROP TABLE``, and the six
intents with no mechanism report the refusal and run nothing.
"""

import argparse

import pytest
from rhosocial.activerecord.cli.commands.partition import INTENTS, build_request
from rhosocial.activerecord.cli.errors import EXIT_CONFIRMATION_REQUIRED, EXIT_USAGE

from rhosocial.activerecord.backend.impl.bigquery.cli import (
    COMMAND_NAMES,
    get_handler,
)
from rhosocial.activerecord.backend.impl.bigquery.cli import partition as partition_cli
from rhosocial.activerecord.backend.impl.bigquery.cli import register_commands

#: The intents whose execution changes partitioning that already exists, and
#: therefore the ones that carry ``--yes``.
DESTRUCTIVE_INTENTS = ["drop", "split", "merge", "retention", "table_alter", "table_drop"]

#: The intents that only declare something new, so they need no confirmation.
NON_DESTRUCTIVE_INTENTS = ["build", "add"]


def _parser():
    """The parser ``__main__`` builds, without touching ``sys.argv``."""
    parser = argparse.ArgumentParser(prog="rhosocial-activerecord-bigquery")
    subparsers = parser.add_subparsers(dest="command")
    register_commands(subparsers)
    return parser


def _args(intent, *extra, strategy="RANGE"):
    """One intent parsed with its strategy, its table and whatever else."""
    argv = ["partition", intent, "--strategy", strategy, "--table", "events", *extra]
    return _parser().parse_args(argv)


def _request(args):
    """The request core maps from this CLI's namespace.

    The intent is restated into core's place (``command``) exactly as the
    handler does when it hands the invocation over; every other attribute is
    the parser's own, which is the pin this keeps on core's destinations.
    """
    return build_request(argparse.Namespace(**{**vars(args), "command": args.intent}))


class _Backend:
    """Records what the handler asked of the backend; connects to nothing real.

    The dialect is the real one: planning reads the capability switches and
    renders from it, and only the connection and the execution are doubled --
    which is exactly the seam the other CLI modules' tests use.
    """

    def __init__(self, connection_config=None, **kwargs):
        from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

        self.connection_config = connection_config
        self.dialect = BigQueryDialect()
        self._client = None
        self.calls = []

    def connect(self):
        self._client = object()
        self.calls.append("connect")

    def execute(self, sql, params=(), options=None):
        self.calls.append(("execute", sql, params))
        return None

    def disconnect(self):
        self._client = None
        self.calls.append("disconnect")


class _RecordingBackend(_Backend):
    """Keeps every instance built, so a test can ask what it was handed."""

    instances = []

    def __init__(self, connection_config=None, **kwargs):
        super().__init__(connection_config, **kwargs)
        type(self).instances.append(self)


def _one_recorded():
    """The single backend the last handler run built."""
    (backend,) = _RecordingBackend.instances
    return backend


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def test_partition_is_a_registered_command():
    assert "partition" in COMMAND_NAMES
    handler = get_handler("partition")
    assert callable(handler)
    assert handler is partition_cli.handle


def test_a_missing_intent_exits_non_zero(capsys):
    args = _parser().parse_args(["partition"])
    with pytest.raises(SystemExit) as exc_info:
        partition_cli.handle(args)
    assert exc_info.value.code == 1
    err = capsys.readouterr().err
    assert "Please specify a partition intent" in err
    # The message names the intents rather than leaving the caller to guess.
    assert ", ".join(INTENTS) in err


def test_an_unknown_intent_is_refused_by_argparse():
    with pytest.raises(SystemExit) as exc_info:
        _parser().parse_args(["partition", "scheme_change", "--strategy", "RANGE"])
    # argparse refuses an unregistered intent before any handler runs.
    assert exc_info.value.code == 2


def test_the_intent_does_not_take_over_the_command_destination():
    """The top level dispatches on ``command``; the intent may not overwrite it.

    ``get_handler`` reads ``args.command``, so an intent parked there would
    send it the intent's name instead of ``partition`` -- the whole run would
    fail with "unknown command" before the handler existed.
    """
    args = _args("build", "--definition", "DATE(ts)")
    assert args.command == "partition"
    assert args.intent == "build"


# ---------------------------------------------------------------------------
# The parser
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("intent", INTENTS)
def test_every_intent_parses_with_its_strategy(intent):
    args = _args(intent, "--project", "test", "--dataset", "test_dataset")
    assert args.intent == intent
    assert args.strategy == "RANGE"
    assert args.table == "events"
    assert args.dry_run is False


@pytest.mark.parametrize("intent", INTENTS)
def test_strategy_is_required(intent):
    with pytest.raises(SystemExit):
        _parser().parse_args(["partition", intent, "--table", "events"])


@pytest.mark.parametrize("intent", DESTRUCTIVE_INTENTS)
def test_the_destructive_intents_carry_the_confirmation_flag(intent):
    args = _args(intent, "--yes")
    assert args.yes is True


@pytest.mark.parametrize("intent", NON_DESTRUCTIVE_INTENTS)
def test_the_non_destructive_intents_carry_no_confirmation_flag(intent):
    with pytest.raises(SystemExit):
        _parser().parse_args(["partition", intent, "--strategy", "RANGE", "--yes"])


@pytest.mark.parametrize("intent", INTENTS)
def test_each_intent_takes_the_connection_flags(intent):
    """The connection words are the other subcommands' -- project/dataset/
    credentials or the emulator, resolved the same way."""
    args = _args(
        intent,
        "--project",
        "my-project",
        "--dataset",
        "my_dataset",
        "--api-endpoint",
        "http://localhost:9050",
    )
    assert args.project == "my-project"
    assert args.dataset == "my_dataset"
    assert args.api_endpoint == "http://localhost:9050"


def test_the_async_pair_is_offered_and_carried():
    """The awaited path runs: core builds an async context for it.

    ``add_connection_args`` offers the ``--async`` pair by default, and the
    invocation hands the shared group the flag with it -- a stand-in without
    it would give the awaited path a *synchronous* ``apply_change`` to await,
    which fails at the first write rather than at the plan.
    """
    args = _parser().parse_args(["partition", "build", "--strategy", "RANGE", "--async"])
    assert args.is_async is True


def test_output_choice_is_offered_on_every_intent():
    # Core's shared handler prints one JSON payload when asked; without the
    # flag here the spelling is an argparse error before a plan is made.
    for intent in INTENTS:
        parsed = _parser().parse_args(["partition", intent, "--strategy", "RANGE", "-o", "json"])
        assert parsed.output == "json"


def test_build_carries_the_declaration_words():
    args = _args(
        "build",
        "--key",
        "created_day",
        "--key",
        "tenant",
        "--definition",
        "DATE(ts)",
        "--count",
        "4",
        "--subpartition-by",
        "HASH",
        "--subpartition-count",
        "2",
        "--interval",
        "NUMTODSINTERVAL(1, 'DAY')",
        "--cluster-key",
        "tenant",
        "--source",
        "fk_events_tenant",
    )
    assert args.key == ["created_day", "tenant"]
    assert args.definition == ["DATE(ts)"]
    assert args.count == 4
    assert args.subpartition_by == "HASH"
    assert args.subpartition_count == 2
    assert args.interval == "NUMTODSINTERVAL(1, 'DAY')"
    assert args.cluster_key == ["tenant"]
    assert args.source == "fk_events_tenant"


def test_add_carries_the_definition_name_and_subpartition_words():
    args = _args(
        "add",
        "--definition",
        "p0",
        "--name",
        "p1",
        "--subpartition-by",
        "HASH",
        "--subpartition-count",
        "3",
    )
    assert args.definition == ["p0"]
    assert args.name == ["p1"]
    assert args.subpartition_by == "HASH"
    assert args.subpartition_count == 3


def test_drop_carries_the_partition_names():
    args = _args("drop", "--name", "p0", "--name", "p1")
    assert args.name == ["p0", "p1"]


@pytest.mark.parametrize("intent", ["split", "merge"])
def test_split_and_merge_carry_the_source_and_target_words(intent):
    args = _args(
        intent, "--source", "p0", "--target", "LESS THAN (10)", "--target", "LESS THAN (20)"
    )
    assert args.source == "p0"
    assert args.target == ["LESS THAN (10)", "LESS THAN (20)"]


def test_retention_carries_the_cutoff():
    args = _args("retention", "--cutoff", "2026-01-01")
    assert args.cutoff == "2026-01-01"


def test_table_alter_carries_the_mode_and_the_count():
    args = _args("table_alter", "--mode", "coalesce", "--count", "4")
    assert args.mode == "coalesce"
    assert args.count == 4


def test_table_drop_carries_nothing_beyond_the_shared_words():
    """Dropping the table addresses it, so ``--table`` is the whole request."""
    args = _args("table_drop")
    assert args.table == "events"


# ---------------------------------------------------------------------------
# The request mapping, which is core's
# ---------------------------------------------------------------------------


class TestRequestMapping:
    """The destinations are core's, so core's ``build_request`` reads them.

    Only identifiers, counts and declared words travel: the suggestion layer
    decides what it can answer, and a value it cannot read surfaces as a
    refusal with a reason rather than a guess made here.
    """

    def test_build_maps_the_declaration_onto_the_request(self):
        from rhosocial.activerecord.backend.suggestion import PartitionStrategy

        request = _request(
            _args(
                "build",
                "--key",
                "created_day",
                "--definition",
                "DATE(ts)",
                "--cluster-key",
                "tenant",
                "--subpartition-by",
                "HASH",
                "--subpartition-count",
                "2",
            )
        )
        assert request.strategy is PartitionStrategy.RANGE
        assert request.keys == ("created_day",)
        assert request.definitions == ("DATE(ts)",)
        assert request.cluster_keys == ("tenant",)
        assert request.subpartition.strategy is PartitionStrategy.HASH
        assert request.subpartition.count == 2

    def test_add_maps_the_table_definitions_and_subpartition(self):
        from rhosocial.activerecord.backend.suggestion import PartitionStrategy

        request = _request(
            _args(
                "add",
                "--definition",
                "p0",
                "--subpartition-by",
                "KEY",
                "--subpartition-count",
                "3",
            )
        )
        assert request.table == "events"
        assert request.definitions == ("p0",)
        assert request.subpartition.strategy is PartitionStrategy.KEY
        assert request.subpartition.count == 3

    def test_drop_maps_the_names(self):
        request = _request(_args("drop", "--name", "p0", "--name", "p1"))
        assert request.names == ("p0", "p1")

    @pytest.mark.parametrize("intent", ["split", "merge"])
    def test_split_and_merge_map_the_source_and_target(self, intent):
        request = _request(_args(intent, "--source", "p0", "--target", "b1", "--target", "b2"))
        assert request.source == "p0"
        assert request.target == ("b1", "b2")

    def test_retention_maps_the_cutoff(self):
        request = _request(_args("retention", "--cutoff", "2026-01-01"))
        assert request.cutoff == "2026-01-01"

    def test_table_alter_maps_the_mode_and_the_count(self):
        request = _request(_args("table_alter", "--mode", "coalesce", "--count", "4"))
        assert request.mode.value == "coalesce"
        assert request.count == 4

    def test_table_drop_maps_the_table(self):
        request = _request(_args("table_drop"))
        assert request.table == "events"

    def test_an_unknown_strategy_word_is_a_usage_error(self):
        with pytest.raises(Exception) as exc_info:
            _request(_args("drop", strategy="NOPE"))
        assert exc_info.value.exit_code == EXIT_USAGE


# ---------------------------------------------------------------------------
# The handler
# ---------------------------------------------------------------------------


def test_the_connection_flags_build_the_backend(monkeypatch):
    """The sibling pattern: the connection resolves flags, then builds."""
    _RecordingBackend.instances.clear()
    monkeypatch.setattr(partition_cli, "BigQueryBackend", _RecordingBackend)
    partition_cli.handle(
        _args(
            "build",
            "--definition",
            "DATE(ts)",
            "--dry-run",
            "--project",
            "my-project",
            "--dataset",
            "my_dataset",
        )
    )
    backend = _one_recorded()
    assert backend.connection_config.project == "my-project"
    assert backend.connection_config.dataset == "my_dataset"


def test_build_dry_run_renders_the_partition_clause(monkeypatch, capsys):
    _RecordingBackend.instances.clear()
    monkeypatch.setattr(partition_cli, "BigQueryBackend", _RecordingBackend)
    partition_cli.handle(
        _args("build", "--definition", "DATE(ts)", "--cluster-key", "tenant", "--dry-run")
    )
    out = capsys.readouterr().out
    assert "Partition change 'build': capability=native, state=actions" in out
    assert "--  PARTITION BY DATE(ts) CLUSTER BY tenant" in out
    assert "-- 1 statement(s) rendered; no changes written" in out


def test_a_dry_run_opens_no_connection(monkeypatch):
    """Rendering reads the dialect, so the dry run never reaches the project."""
    _RecordingBackend.instances.clear()
    monkeypatch.setattr(partition_cli, "BigQueryBackend", _RecordingBackend)
    partition_cli.handle(_args("build", "--definition", "DATE(ts)", "--dry-run"))
    backend = _one_recorded()
    assert backend.calls == []
    assert backend._client is None


def test_the_destructive_dry_run_renders_without_being_asked(monkeypatch, capsys):
    """A dry run writes nothing, so it renders a destructive chain unaided.

    ``table_drop`` is the one destructive intent BigQuery has a mechanism
    for, and the point of its dry run is to show the ``DROP TABLE`` it would
    run -- the invocation handed to the shared group carries the render
    authorisation by construction.
    """
    _RecordingBackend.instances.clear()
    monkeypatch.setattr(partition_cli, "BigQueryBackend", _RecordingBackend)
    partition_cli.handle(_args("table_drop", "--dry-run"))
    out = capsys.readouterr().out
    assert "Partition change 'table_drop': capability=native, state=actions" in out
    assert "-- DROP TABLE `events`" in out
    assert "-- 1 statement(s) rendered; no changes written" in out
    assert _one_recorded().calls == []


@pytest.mark.parametrize(
    "intent",
    ["add", "drop", "split", "merge", "retention", "table_alter"],
)
def test_an_intent_with_no_mechanism_reports_the_refusal_and_runs_nothing(
    monkeypatch, capsys, intent
):
    """The refusal is the backend's answer, kept out of the CLI's way.

    Each of the six intents without a mechanism is refused by the suggestion
    layer, and the outcome carries that forward: nothing is applied, and the
    project is never asked. What a user reads is the outcome's report, which
    says the intent is unaddressable rather than inventing a statement.
    """
    _RecordingBackend.instances.clear()
    monkeypatch.setattr(partition_cli, "BigQueryBackend", _RecordingBackend)
    partition_cli.handle(_args(intent, "--dry-run"))
    backend = _one_recorded()
    assert backend.calls == []

    out = capsys.readouterr().out
    assert f"Partition change '{intent}': capability=native, state=unsupported" in out
    assert "unaddressable" in out
    # No statement was invented for the intent.
    assert "PARTITION BY" not in out
    assert "DROP TABLE" not in out


def test_a_refusal_needs_no_confirmation(monkeypatch, capsys):
    """A refused intent changes nothing, so ``--yes`` is not asked for it."""
    _RecordingBackend.instances.clear()
    monkeypatch.setattr(partition_cli, "BigQueryBackend", _RecordingBackend)
    partition_cli.handle(_args("drop", "--name", "p0"))
    backend = _one_recorded()
    assert not any(isinstance(call, tuple) for call in backend.calls)
    assert "state=unsupported" in capsys.readouterr().out


def test_the_actionable_destructive_intent_without_yes_refuses(monkeypatch, capsys):
    """``table_drop`` is the one destructive intent with a mechanism here.

    Without ``--yes`` a non-interactive run refuses and names the flag, and
    nothing is executed against the project. The five refusals never reach
    the gate -- an intent that changes nothing needs no confirmation, which is
    what ``test_a_refusal_needs_no_confirmation`` checks.
    """
    _RecordingBackend.instances.clear()
    monkeypatch.setattr(partition_cli, "BigQueryBackend", _RecordingBackend)
    with pytest.raises(SystemExit) as exc_info:
        partition_cli.handle(_args("table_drop"))
    assert exc_info.value.code == EXIT_CONFIRMATION_REQUIRED
    captured = capsys.readouterr()
    assert "Pass --yes to confirm" in captured.err
    assert captured.out == ""
    backend = _one_recorded()
    assert not any(isinstance(call, tuple) for call in backend.calls)


def test_the_actionable_destructive_intent_with_yes_applies(monkeypatch, capsys):
    _RecordingBackend.instances.clear()
    monkeypatch.setattr(partition_cli, "BigQueryBackend", _RecordingBackend)
    partition_cli.handle(_args("table_drop", "--yes"))
    backend = _one_recorded()
    assert ("execute", "DROP TABLE `events`", ()) in backend.calls
    assert backend.calls[0] == "connect"
    assert backend.calls[-1] == "disconnect"
    assert "Partition change 'table_drop'" in capsys.readouterr().out


def test_an_unknown_strategy_word_exits_with_the_usage_code(capsys):
    with pytest.raises(SystemExit) as exc_info:
        partition_cli.handle(_args("drop", strategy="NOPE"))
    assert exc_info.value.code == EXIT_USAGE
    assert "unknown --strategy" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# The refusal's own vocabulary, asserted where it is declared
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "intent,expected",
    [
        ("add", "INSERT the rows"),
        ("drop", "DELETE the rows in the partition"),
        ("split", "separate tables per range"),
        ("merge", "CREATE OR REPLACE TABLE"),
        ("retention", "partition_expiration_days"),
        ("table_alter", "recreated with the new partitioning"),
    ],
)
def test_the_suggestion_names_the_alternative_the_report_summarises(intent, expected):
    """The prose the outcome's state abbreviates is declared by the dialect.

    The outcome says *unaddressable*; what BigQuery offers instead is the
    suggestion's reason, read here straight from the mixin so a rewrite of the
    CLI cannot quietly drop the alternative.
    """
    from rhosocial.activerecord.backend.suggestion import PartitionRequest

    from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

    dialect = BigQueryDialect()
    request = getattr(PartitionRequest, f"for_{intent}")(None, table="events")
    suggestion = getattr(dialect, f"suggest_partition_{intent}")(request)
    assert suggestion.operations is False
    assert expected in suggestion.reason
    assert suggestion.alternatives
