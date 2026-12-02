# tests/rhosocial/activerecord_bigquery_test/feature/backend/introspection/test_introspect_families_cli.py
"""The eight families, as the BigQuery CLI asks for them.

No project and no credentials are needed here. What is checked is the wiring
the CLI owns: that each type reaches its introspector method, that NAME and
the type-specific flags arrive as arguments rather than being parsed and
dropped, that a family this project refuses is refused, and that a figure the
server will not answer stays "cannot be measured" instead of becoming an empty
row. Whether the answer is right is the introspector's question, and the live
tests carry it.

Five of the eight are gated, not answered: ``INFORMATION_SCHEMA`` describes
objects rather than a statistics collector, so ``unused-indexes``,
``table-stats``, ``runtime``, ``index-stats`` and ``dependencies`` are refused
at the capability question. Their branches are still asserted here, by holding
the gate open, because "the CLI can ask this and is told no" and "the CLI
cannot ask this" are different contracts and only one of them is true. ``ddl``
is not offered at all -- ``supports_ddl_extraction()`` is False and no
extraction statement exists -- so it is absent from the advertised surface.

Three answer, and the profile speaks for the one cost a reader has to know:
BigQuery bills bytes read, so a profile is a full scan. That sentence belongs
on stderr so stdout stays parseable, and each row's ``source`` says the
figures are exact counts rather than estimates.

The two catalogue questions the dialect answers beyond the listings are here
too: ``database`` (the project-level question, answered by ``@@project_id``)
and ``partitions`` (the engine's own view). Both were ``supports_*``-True
before this change, so the CLI could not ask what it already advertised --
the defect §6 exists to prevent.
"""

import argparse
import json
from typing import Optional

import pytest
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.dialect.protocols import (
    DataProfileIntrospectionSupport,
    DdlExtractionIntrospectionSupport,
    OperationalStatsIntrospectionSupport,
    StructureIntrospectionSupport,
)
from rhosocial.activerecord.backend.introspection.types import (
    ColumnDataProfile,
    ColumnValueFrequency,
    JoinCoverage,
    PartitionBound,
    PartitionScheme,
    PartitionState,
    TableType,
)

from rhosocial.activerecord.backend.impl.bigquery.cli import introspect as introspect_cli
from rhosocial.activerecord.backend.impl.bigquery.cli import output as output_mod
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.introspection.types import (
    BigQueryRoutineInfo,
)
from rhosocial.activerecord.backend.impl.bigquery.mixins import (
    introspection as mixins_introspection,
)
from support.rich_env import no_rich

#: Every assertion here is about what the CLI asked and what it reported -- the
#: method a family reaches, the arguments that arrived, the row it printed. That
#: is the JSON deliverable of the no-rich run; with rich the default ``-o table``
#: replaces the text, and the rendering itself is smoked in
#: ``test_cli_rich_smoke.py``.
pytestmark = no_rich

#: The eight families this change wires, and the switch that gates each.
#: The dialect declares three of them; the rest it declines, and the refusal
#: is the answer this backend gives rather than an empty row.
NEW_FAMILIES = {
    "unused-indexes": "supports_unused_indexes_detection",
    "table-stats": "supports_table_stats",
    "runtime": "supports_runtime_stats",
    "index-stats": "supports_index_stats",
    "dependencies": "supports_object_dependencies",
    "column-profiles": "supports_column_data_profile",
    "value-samples": "supports_column_value_sample",
    "join-coverage": "supports_join_coverage",
}

#: The families that answer for the whole dataset and take no NAME.
WHOLE_DATASET_FAMILIES = (
    "unused-indexes",
    "table-stats",
    "runtime",
    "index-stats",
)

#: The families that scan the rows, and so answer here.
ROW_FAMILIES = (
    "column-profiles",
    "value-samples",
    "join-coverage",
)

#: The three questions the dialect answers from the catalogue, beyond the
#: listings: the project-level database question, the routines family and
#: this engine's own partitions view. None is declined, so none is a refusal.
CATALOGUE_FAMILIES = ("database", "routines", "partitions")

#: The introspection probes this CLI gates on, classified by the core
#: protocol family that now owns each. Core split the single
#: ``IntrospectionSupport`` into four families, so a switch's family is what
#: decides which CLI families ask the same question and which are declined
#: for the same reason. The three backend-specific switches --
#: ``supports_dataset_introspection``, ``supports_routine_introspection`` and
#: ``supports_partition_metadata_introspection`` -- belong to no core family
#: and are deliberately absent here.
GATED_PROBE_FAMILIES = {
    "supports_table_introspection": StructureIntrospectionSupport,
    "supports_view_introspection": StructureIntrospectionSupport,
    "supports_column_introspection": StructureIntrospectionSupport,
    "supports_database_info": StructureIntrospectionSupport,
    "supports_unused_indexes_detection": OperationalStatsIntrospectionSupport,
    "supports_table_stats": OperationalStatsIntrospectionSupport,
    "supports_runtime_stats": OperationalStatsIntrospectionSupport,
    "supports_index_stats": OperationalStatsIntrospectionSupport,
    "supports_object_dependencies": OperationalStatsIntrospectionSupport,
    "supports_column_data_profile": DataProfileIntrospectionSupport,
    "supports_column_value_sample": DataProfileIntrospectionSupport,
    "supports_join_coverage": DataProfileIntrospectionSupport,
}

#: Each family's answers on this dialect, member by member. The positive set
#: is implemented and answers True; the negative set is declined and answers
#: False. Operational statistics and DDL extraction are declined as whole
#: families -- INFORMATION_SCHEMA has no counters and BigQuery keeps no
#: retrieval text -- so their negative entries carry the refusal the
#: formatters raise, asserted by ``TestTheIntrospectionProtocolFamilies``.
FAMILY_ANSWERS = {
    StructureIntrospectionSupport: {
        "supports_introspection": True,
        "supports_database_info": True,
        "supports_table_introspection": True,
        "supports_column_introspection": True,
        "supports_view_introspection": True,
        "supports_table_storage_introspection": True,
        "supports_index_introspection": False,
        "supports_foreign_key_introspection": False,
        "supports_trigger_introspection": False,
        "supports_extensions": False,
    },
    OperationalStatsIntrospectionSupport: {
        "supports_runtime_stats": False,
        "supports_index_stats": False,
        "supports_table_stats": False,
        "supports_unused_indexes_detection": False,
        "supports_object_dependencies": False,
    },
    DataProfileIntrospectionSupport: {
        "supports_column_data_profile": True,
        "supports_column_value_sample": True,
        "supports_join_coverage": True,
    },
    DdlExtractionIntrospectionSupport: {
        "supports_ddl_extraction": False,
        "supports_ddl_extraction_native": False,
    },
}


class _RecordingIntrospector:
    """Records each introspection call, and returns what the test declared.

    ``__getattr__`` is the whole implementation: a test names the method once,
    in the assertion, and a branch that reaches a different one fails on the
    recorded name rather than on an attribute error that would hide the typo.
    """

    def __init__(self, results: Optional[dict] = None) -> None:
        self.results = results or {}
        self.calls = []

    def __getattr__(self, name: str):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return self.results.get(name)

        return call


class _AsyncRecordingIntrospector(_RecordingIntrospector):
    """The async shape of the same recorder: methods are awaited, calls are not."""

    def __getattr__(self, name: str):
        async def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return self.results.get(name)

        return call


def _args(command: str, name: Optional[str] = None, **overrides) -> argparse.Namespace:
    """The attributes a parsed invocation carries, with sane defaults."""
    values = dict(
        output="json",
        rich_ascii=False,
        command=command,
        name=name,
        dataset="my_dataset",
        use_async=False,
        include_system=False,
        column=None,
        right_table=None,
        right_column=None,
    )
    values.update(overrides)
    return argparse.Namespace(**values)


def _IntrospectionDatabaseInfo():
    """The record the project-level question answers with."""
    from rhosocial.activerecord.backend.introspection.types import (
        IntrospectionDatabaseInfo,
    )

    return IntrospectionDatabaseInfo(
        name="my-project",
        version="3.0.0",
        version_tuple=(3, 0, 0),
        vendor="BigQuery",
    )


class _BackendStub:
    """A backend that connects, answers from the recorder and records nothing else.

    ``dialect`` is the real one so a capability switch answers the way it does
    against a project; ``_client`` is the sentinel the runner uses to decide
    whether there is anything to disconnect.
    """

    dialect = BigQueryDialect()
    _client = object()

    def __init__(self, introspector) -> None:
        self.introspector = introspector
        self.disconnected = False

    def connect(self) -> None:
        pass

    def disconnect(self) -> None:
        self.disconnected = True


class _AsyncBackendStub(_BackendStub):
    async def connect(self) -> None:
        pass

    async def disconnect(self) -> None:
        self.disconnected = True


def _run_sync(monkeypatch, introspector, args, gate_open: bool = False) -> None:
    backend = _BackendStub(introspector)
    monkeypatch.setattr(introspect_cli, "_build_backend", lambda _args: backend)
    if gate_open:
        # The branch is asserted without the project's answer: the gate is
        # what refuses these families, and it is tested on its own below.
        monkeypatch.setattr(introspect_cli, "_require_capability", lambda *a: None)
    introspect_cli.handle(args)


def _run_async(monkeypatch, introspector, args, gate_open: bool = False) -> None:
    backend = _AsyncBackendStub(introspector)
    monkeypatch.setattr(introspect_cli, "_build_backend", lambda _args: backend)
    if gate_open:
        monkeypatch.setattr(introspect_cli, "_require_capability", lambda *a: None)
    introspect_cli.handle(args)


class TestTheDatasetWideFamilies:
    """The counters and listings describe the dataset, so NAME is refused."""

    @pytest.mark.parametrize(
        "command, method",
        [
            ("unused-indexes", "list_unused_indexes"),
            ("table-stats", "list_table_usage_stats"),
            ("runtime", "list_runtime_metrics"),
            ("index-stats", "list_index_usage_stats"),
        ],
    )
    def test_the_family_asks_its_method_for_the_whole_dataset(self, command, method, monkeypatch):
        introspector = _RecordingIntrospector({method: []})

        # The gate open because these four are refused by this backend;
        # what is asserted is the branch behind the refusal.
        _run_sync(monkeypatch, introspector, _args(command), gate_open=True)

        assert introspector.calls == [(method, (), {"schema": "my_dataset"})]

    @pytest.mark.parametrize("command", WHOLE_DATASET_FAMILIES)
    def test_a_name_is_refused(self, command, capsys):
        with pytest.raises(SystemExit) as excinfo:
            introspect_cli._validate_name(_args(command, "orders"))

        assert excinfo.value.code == 2
        assert "does not take an object name" in capsys.readouterr().err


class TestTheNameRuleTable:
    """The NAME rule is a table, and a table nobody asserts is a guess.

    Three pinning levels: the whole table as data (so editing one command's
    answer is a visible change to a literal rather than a drift), the set (so a
    command cannot be advertised without someone deciding what NAME means for
    it), and the behaviour (so the table is what a run actually applies rather
    than text that happens to sit beside code that ignores it). The set-level
    check is what the cross-repository clause of ``.claude/rules/constants.md``
    asks for: a private table read in several places earns its name because
    the readings are asserted.
    """

    def test_every_advertised_command_has_a_rule(self):
        assert set(introspect_cli._NAME_RULE) == set(introspect_cli.INTROSPECT_TYPES)

    def test_the_table_says_what_each_commands_name_means(self):
        assert introspect_cli._NAME_RULE == {
            "tables": "forbidden",
            "views": "forbidden",
            "routines": "optional",
            "columns": "required",
            "datasets": "forbidden",
            "database": "forbidden",
            "partitions": "required",
            "unused-indexes": "forbidden",
            "table-stats": "forbidden",
            "runtime": "forbidden",
            "index-stats": "forbidden",
            "dependencies": "optional",
            "column-profiles": "required",
            "value-samples": "required",
            "join-coverage": "required",
        }

    def test_the_table_covers_no_command_the_parser_does_not_offer(self):
        assert set(introspect_cli._NAME_RULE) - set(introspect_cli.INTROSPECT_TYPES) == set()

    @pytest.mark.parametrize(
        "command",
        sorted(k for k, rule in introspect_cli._NAME_RULE.items() if rule == "forbidden"),
    )
    def test_a_forbidden_name_is_refused_by_the_table(self, command, capsys):
        with pytest.raises(SystemExit) as excinfo:
            introspect_cli._validate_name(_args(command, "orders"))

        assert excinfo.value.code == 2
        assert "does not take an object name" in capsys.readouterr().err

    @pytest.mark.parametrize(
        "command",
        sorted(k for k, rule in introspect_cli._NAME_RULE.items() if rule == "required"),
    )
    def test_a_required_name_is_required_by_the_table(self, command, capsys):
        """A missing required NAME is an incomplete invocation, exit 1 -- the
        code a missing ``--dataset`` gets, because 2 is reserved for a request
        this command declines to serve.
        """
        with pytest.raises(SystemExit) as excinfo:
            introspect_cli._validate_name(_args(command))

        assert excinfo.value.code == 1
        assert "a table name is required for the" in capsys.readouterr().err

    @pytest.mark.parametrize(
        "command",
        sorted(k for k, rule in introspect_cli._NAME_RULE.items() if rule == "optional"),
    )
    def test_an_optional_name_may_be_given_or_not(self, command):
        introspect_cli._validate_name(_args(command))
        introspect_cli._validate_name(_args(command, "orders"))

    def test_the_positional_is_declared_for_exactly_the_named_commands(self):
        """The parser and the validator read the same decision.

        A command that takes a positional is one the table marks required or
        optional, and one the table marks forbidden takes none -- argparse
        refuses a stray one there rather than the validator having to.
        """
        named = set(introspect_cli._NAME_COMMANDS) | set(introspect_cli._OPTIONAL_NAME_COMMANDS)
        assert named == {
            command
            for command, rule in introspect_cli._NAME_RULE.items()
            if rule in ("required", "optional")
        }
        for command in introspect_cli.INTROSPECT_TYPES:
            assert (command in named) == (
                command in introspect_cli._NAME_RULE
                and introspect_cli._NAME_RULE[command] != "forbidden"
            )


class TestTheOutputList:
    """The format list lives beside the factory that has to produce it.

    ``OUTPUT_CHOICES`` used to sit in this module, two definitions from the
    provider that answers it, which is what let "offered" and "producible"
    drift apart. Beside the factory the loop can be closed: every advertised
    format maps to a provider, and the four the parser offers are exactly the
    four the factory builds.
    """

    def test_the_parser_offers_the_list_output_declares(self):
        assert introspect_cli.OUTPUT_CHOICES is output_mod.OUTPUT_CHOICES

    @pytest.mark.parametrize("output_format", output_mod.OUTPUT_CHOICES)
    def test_every_offered_format_builds_a_provider(self, output_format):
        provider = output_mod.create_provider(output_format)

        # ``table`` degrades to the JSON provider when rich is missing, which
        # is the factory's own documented fallback rather than a refusal.
        if output_format == "table":
            expected = "RichOutputProvider" if output_mod.RICH_AVAILABLE else "JsonOutputProvider"
        elif output_format == "json":
            expected = "JsonOutputProvider"
        elif output_format == "csv":
            expected = "CsvOutputProvider"
        else:
            expected = "TsvOutputProvider"
        assert type(provider).__name__ == expected, output_format

    def test_the_list_is_the_four_formats_the_factory_answers(self):
        """A fifth entry would be advertising an output the factory cannot build."""
        assert output_mod.OUTPUT_CHOICES == ["table", "json", "csv", "tsv"]


class TestTheColumnProfilesBranch:
    """One scan, billed, and the cost said before the rows."""

    def _profile(self) -> ColumnDataProfile:
        return ColumnDataProfile(
            schema="my_dataset",
            table_name="orders",
            column_name="status",
            null_fraction=0.0,
            distinct_count=3,
            min_value="a",
            max_value="c",
            row_count=100,
            source="aggregate",
        )

    def test_the_table_is_asked_for_by_name(self, monkeypatch):
        introspector = _RecordingIntrospector({"list_column_data_profiles": [self._profile()]})

        _run_sync(monkeypatch, introspector, _args("column-profiles", "orders"))

        assert introspector.calls == [
            ("list_column_data_profiles", ("orders",), {"schema": "my_dataset"})
        ]

    def test_the_billed_scan_is_stated_to_the_reader(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector({"list_column_data_profiles": [self._profile()]})

        _run_sync(monkeypatch, introspector, _args("column-profiles", "orders"))

        err = capsys.readouterr().err
        assert "scan" in err
        assert "bills by bytes read" in err

    def test_the_cost_note_does_not_break_stdout(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector({"list_column_data_profiles": [self._profile()]})

        _run_sync(monkeypatch, introspector, _args("column-profiles", "orders"))

        out = capsys.readouterr().out
        assert out.lstrip().startswith("[")

    def test_the_figures_say_they_are_exact_counts(self, monkeypatch, capsys):
        """``source`` is a column, not a footnote: the numbers are counts."""
        introspector = _RecordingIntrospector({"list_column_data_profiles": [self._profile()]})

        _run_sync(monkeypatch, introspector, _args("column-profiles", "orders"))

        row = json.loads(capsys.readouterr().out)[0]
        assert row["source"] == "aggregate"
        assert row["distinct_count"] == 3
        assert row["row_count"] == 100


class TestTheValueSamplesBranch:
    """A table and a column, and the flag that names it."""

    def test_the_table_and_column_reach_the_introspector(self, monkeypatch):
        introspector = _RecordingIntrospector(
            {"sample_column_values": [ColumnValueFrequency(value="a", count=7)]}
        )

        _run_sync(
            monkeypatch,
            introspector,
            _args("value-samples", "orders", column="status"),
        )

        assert introspector.calls == [
            ("sample_column_values", ("orders", "status"), {"schema": "my_dataset"})
        ]

    def test_a_missing_table_is_an_incomplete_invocation(self, monkeypatch, capsys):
        with pytest.raises(SystemExit) as excinfo:
            _run_sync(monkeypatch, _RecordingIntrospector({}), _args("value-samples"))

        assert excinfo.value.code == 1
        assert "table name is required" in capsys.readouterr().err

    def test_a_missing_column_is_an_incomplete_invocation(self, monkeypatch, capsys):
        introspect_cli._refuse_unused_arguments(_args("value-samples", "orders"))

        with pytest.raises(SystemExit) as excinfo:
            _run_sync(monkeypatch, _RecordingIntrospector({}), _args("value-samples", "orders"))

        assert excinfo.value.code == 1
        assert "--column is required" in capsys.readouterr().err

    def test_the_most_frequent_values_are_printed(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector(
            {"sample_column_values": [ColumnValueFrequency(value="a", count=7)]}
        )

        _run_sync(
            monkeypatch,
            introspector,
            _args("value-samples", "orders", column="status"),
        )

        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["value"] == "a"
        assert payload[0]["count"] == 7

    def test_no_measurement_is_an_error(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector({"sample_column_values": None})

        with pytest.raises(SystemExit) as excinfo:
            _run_sync(
                monkeypatch,
                introspector,
                _args("value-samples", "orders", column="status"),
            )

        assert excinfo.value.code == 1
        assert "could not measure" in capsys.readouterr().err


class TestTheJoinCoverageBranch:
    """Four names, both sides of the measurement, in the order they are asked."""

    def _coverage(self) -> JoinCoverage:
        return JoinCoverage(
            left_table="orders",
            left_column="buyer_id",
            right_table="users",
            right_column="id",
            left_coverage=1.0,
            right_coverage=0.75,
        )

    def test_the_four_names_reach_the_introspector(self, monkeypatch):
        introspector = _RecordingIntrospector({"estimate_join_coverage": self._coverage()})

        _run_sync(
            monkeypatch,
            introspector,
            _args(
                "join-coverage",
                "orders",
                column="buyer_id",
                right_table="users",
                right_column="id",
            ),
        )

        assert introspector.calls == [
            (
                "estimate_join_coverage",
                ("orders", "buyer_id", "users", "id"),
                {"schema": "my_dataset"},
            )
        ]

    def test_both_fractions_are_reported(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector({"estimate_join_coverage": self._coverage()})

        _run_sync(
            monkeypatch,
            introspector,
            _args(
                "join-coverage",
                "orders",
                column="buyer_id",
                right_table="users",
                right_column="id",
            ),
        )

        payload = json.loads(capsys.readouterr().out)
        assert payload == [
            {
                "left_schema": None,
                "left_table": "orders",
                "left_column": "buyer_id",
                "right_schema": None,
                "right_table": "users",
                "right_column": "id",
                "left_coverage": 1.0,
                "right_coverage": 0.75,
                "extra": {},
            }
        ]

    def test_a_missing_right_table_is_an_incomplete_invocation(self, monkeypatch, capsys):
        with pytest.raises(SystemExit) as excinfo:
            _run_sync(
                monkeypatch,
                _RecordingIntrospector({}),
                _args("join-coverage", "orders", column="buyer_id"),
            )

        assert excinfo.value.code == 1
        err = capsys.readouterr().err
        assert "--right-table" in err
        assert "--right-column" in err

    def test_an_unmeasurable_pair_is_an_error(self, monkeypatch, capsys):
        """``None`` is "not measured", which is not a zero-overlap answer."""
        introspector = _RecordingIntrospector({"estimate_join_coverage": None})

        with pytest.raises(SystemExit) as excinfo:
            _run_sync(
                monkeypatch,
                introspector,
                _args(
                    "join-coverage",
                    "orders",
                    column="buyer_id",
                    right_table="users",
                    right_column="id",
                ),
            )

        assert excinfo.value.code == 1
        assert "could not measure" in capsys.readouterr().err


class TestTheDependenciesBranch:
    """One optional NAME narrows the graph; omitting it asks for all of it."""

    def test_a_named_object_is_asked_for_by_name(self, monkeypatch):
        introspector = _RecordingIntrospector({"list_object_dependencies": []})

        _run_sync(
            monkeypatch,
            introspector,
            _args("dependencies", "orders"),
            gate_open=True,
        )

        assert introspector.calls == [
            ("list_object_dependencies", (), {"object_name": "orders", "schema": "my_dataset"})
        ]

    def test_an_unnamed_run_asks_for_the_whole_graph(self, monkeypatch):
        introspector = _RecordingIntrospector({"list_object_dependencies": []})

        _run_sync(monkeypatch, introspector, _args("dependencies"), gate_open=True)

        assert introspector.calls == [
            ("list_object_dependencies", (), {"object_name": None, "schema": "my_dataset"})
        ]


class TestTheDatabaseBranch:
    """The project-level question, answered by the documented system variable."""

    def test_the_project_is_asked_for_without_a_dataset(self, monkeypatch):
        introspector = _RecordingIntrospector({"get_database_info": _IntrospectionDatabaseInfo()})

        _run_sync(monkeypatch, introspector, _args("database", dataset=None))

        assert introspector.calls == [("get_database_info", (), {})]

    def test_a_name_is_refused(self, capsys):
        """``database`` describes the project the run connected to, so a name
        is refused rather than parsed and dropped."""
        with pytest.raises(SystemExit) as excinfo:
            introspect_cli._validate_name(_args("database", "orders"))

        assert excinfo.value.code == 2
        assert "does not take an object name" in capsys.readouterr().err


class TestTheRoutinesBranch:
    """A listing, and the same read narrowed to one named routine."""

    def _routine(self) -> BigQueryRoutineInfo:
        return BigQueryRoutineInfo(
            routine_name="add_one",
            routine_type="FUNCTION",
            specific_schema="my_dataset",
            routine_schema="my_dataset",
            data_type="INT64",
            routine_body="SQL",
            routine_definition="x + 1",
            is_deterministic=True,
        )

    def test_an_unnamed_run_lists_the_dataset_routines(self, monkeypatch):
        introspector = _RecordingIntrospector({"list_routines": [self._routine()]})

        _run_sync(monkeypatch, introspector, _args("routines"))

        assert introspector.calls == [("list_routines", (), {"schema": "my_dataset"})]

    def test_a_named_run_asks_for_one_routine(self, monkeypatch):
        introspector = _RecordingIntrospector({"get_routine_info": self._routine()})

        _run_sync(monkeypatch, introspector, _args("routines", "add_one"))

        assert introspector.calls == [("get_routine_info", ("add_one",), {"schema": "my_dataset"})]

    def test_a_missing_routine_is_an_error_not_a_blank_listing(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector({"get_routine_info": None})

        with pytest.raises(SystemExit) as excinfo:
            _run_sync(monkeypatch, introspector, _args("routines", "missing"))

        assert excinfo.value.code == 1
        assert "no routine named 'missing'" in capsys.readouterr().err

    def test_the_named_answer_is_one_record(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector({"get_routine_info": self._routine()})

        _run_sync(monkeypatch, introspector, _args("routines", "add_one"))

        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["routine_name"] == "add_one"
        assert payload[0]["routine_type"] == "FUNCTION"
        assert payload[0]["is_deterministic"] is True

    def test_the_family_is_gated_by_its_own_probe(self):
        assert introspect_cli._TYPE_CAPABILITIES["routines"] == "supports_routine_introspection"
        assert BigQueryDialect.supports_routine_introspection(BigQueryDialect()) is True


class TestThePartitionsBranch:
    """One table, answered in core's neutral partition shape."""

    def _state(self):
        return PartitionState(
            scheme=PartitionScheme.RANGE,
            key_expression="created",
            key_columns=("created",),
            bounds=(PartitionBound(name="20260101", row_count=5),),
        )

    def test_the_table_is_asked_for_by_name(self, monkeypatch):
        introspector = _RecordingIntrospector({"get_partition_state": self._state()})

        _run_sync(monkeypatch, introspector, _args("partitions", "orders"))

        assert introspector.calls == [
            ("get_partition_state", ("orders",), {"schema": "my_dataset"})
        ]

    def test_the_answer_is_one_neutral_record(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector({"get_partition_state": self._state()})

        _run_sync(monkeypatch, introspector, _args("partitions", "orders"))

        payload = json.loads(capsys.readouterr().out)
        assert len(payload) == 1
        assert payload[0]["scheme"] == "range"
        assert payload[0]["key_columns"] == ["created"]
        assert payload[0]["bounds"][0]["name"] == "20260101"

    def test_an_unpartitioned_table_is_not_a_blank_listing(self, monkeypatch, capsys):
        introspector = _RecordingIntrospector({"get_partition_state": PartitionState()})

        _run_sync(monkeypatch, introspector, _args("partitions", "plain"))

        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["scheme"] is None
        assert payload[0]["bounds"] == []

    def test_a_missing_name_is_an_incomplete_invocation(self, monkeypatch, capsys):
        """The question is about one table, so a name-less run is not asked."""
        with pytest.raises(SystemExit) as excinfo:
            _run_sync(monkeypatch, _RecordingIntrospector({}), _args("partitions"))

        assert excinfo.value.code == 1
        assert "table name is required" in capsys.readouterr().err


class TestTheArgumentRules:
    def test_a_flag_the_type_does_not_read_is_refused(self, capsys):
        with pytest.raises(SystemExit) as excinfo:
            introspect_cli._refuse_unused_arguments(_args("tables", column="status"))

        assert excinfo.value.code == 2
        assert "does not take --column" in capsys.readouterr().err

    def test_the_right_hand_flags_belong_to_join_coverage_only(self, capsys):
        with pytest.raises(SystemExit) as excinfo:
            introspect_cli._refuse_unused_arguments(
                _args("value-samples", "orders", column="status", right_table="users")
            )

        assert excinfo.value.code == 2
        assert "--right-table" in capsys.readouterr().err

    def test_both_families_that_read_a_column_may_be_given_one(self):
        for command in ("value-samples", "join-coverage"):
            introspect_cli._refuse_unused_arguments(_args(command, column="status"))

    def test_a_required_name_is_required_for_the_new_families(self, monkeypatch, capsys):
        for command in ("column-profiles", "value-samples"):
            with pytest.raises(SystemExit) as excinfo:
                _run_sync(
                    monkeypatch,
                    _RecordingIntrospector({}),
                    _args(command),
                    gate_open=True,
                )
            assert excinfo.value.code == 1


class TestTheCapabilityGate:
    @pytest.mark.parametrize("command, switch", list(NEW_FAMILIES.items()))
    def test_a_family_the_project_refuses_exits_two(self, command, switch, capsys):
        """The gate, not a failed statement, is what answers for a refusal."""

        class _Dialect:
            pass

        setattr(_Dialect, switch, staticmethod(lambda: False))

        class _Backend:
            dialect = _Dialect()

        with pytest.raises(SystemExit) as excinfo:
            introspect_cli._require_capability(_Backend(), _args(command))

        assert excinfo.value.code == 2
        assert "not supported by this server" in capsys.readouterr().err

    @pytest.mark.parametrize("command", ROW_FAMILIES)
    def test_the_row_families_are_not_refused(self, command):
        """These three answer True, so the gate must not refuse them."""
        introspect_cli._require_capability(_BackendStub(_RecordingIntrospector()), _args(command))

    @pytest.mark.parametrize("command", CATALOGUE_FAMILIES)
    def test_the_catalogue_questions_are_not_refused(self, command):
        """Both declare ``supports_*`` True, so the gate must let them run.

        A refused ``database`` or ``partitions`` would be a CLI that could not
        ask a question the dialect advertises -- the same defect the gate
        exists to prevent for the other direction.
        """
        introspect_cli._require_capability(_BackendStub(_RecordingIntrospector()), _args(command))

    def test_a_stub_without_a_dialect_is_not_refused(self):
        introspect_cli._require_capability(object(), _args("tables"))

    def test_the_declined_families_are_refused_by_this_dialect(self, capsys):
        """BigQuery has no statistics collector, and says so at the question."""
        for command in (
            "unused-indexes",
            "table-stats",
            "runtime",
            "index-stats",
            "dependencies",
        ):
            with pytest.raises(SystemExit) as excinfo:
                introspect_cli._require_capability(
                    _BackendStub(_RecordingIntrospector()), _args(command)
                )
            assert excinfo.value.code == 2
            assert "not supported by this server" in capsys.readouterr().err


class TestTheIntrospectionProtocolFamilies:
    """The capability gates, read per family rather than per one protocol.

    The single ``IntrospectionSupport`` is gone, so a list of switches is no
    longer "the protocol's members" -- it is a sample drawn from four families.
    These assertions pin the classification: each gated switch is owned by
    exactly one family, each family's implemented and declined members answer
    as declared, and a family this dialect lacks refuses its formatters instead
    of returning an empty answer.
    """

    def test_each_gated_switch_is_owned_by_exactly_one_family(self):
        for switch, family in GATED_PROBE_FAMILIES.items():
            owners = [
                candidate.__name__ for candidate in FAMILY_ANSWERS if switch in candidate.__dict__
            ]
            assert owners == [family.__name__], switch

    def test_every_family_member_that_is_gated_is_classified(self):
        """A gated switch drawn from a family must name that family.

        ``supports_ddl_extraction`` is absent from ``_TYPE_CAPABILITIES``
        because ``ddl`` is not offered; it is classified all the same, so the
        negative side of the split is complete.
        """
        gated = set(introspect_cli._TYPE_CAPABILITIES.values())
        for family, answers in FAMILY_ANSWERS.items():
            for switch in answers:
                if switch in gated:
                    assert GATED_PROBE_FAMILIES[switch] is family, switch

    @pytest.mark.parametrize(
        "family,answers",
        list(FAMILY_ANSWERS.items()),
        ids=[family.__name__ for family in FAMILY_ANSWERS],
    )
    def test_the_dialect_answers_every_member_of_the_family(self, family, answers):
        dialect = BigQueryDialect()
        for switch, expected in answers.items():
            assert switch in family.__dict__, (family.__name__, switch)
            assert callable(getattr(dialect, switch)), switch
            assert getattr(dialect, switch)() is expected, (
                family.__name__,
                switch,
            )

    def test_a_family_this_dialect_lacks_refuses_its_formatters(self):
        """A declined family is an explicit refusal, never an empty answer."""
        dialect = BigQueryDialect()
        refused = {
            "format_runtime_metrics_query_statement": "runtime stats",
            "format_unused_indexes_query_statement": "unused indexes",
            "format_ddl_statement_query_statement": "ddl extraction",
        }
        for formatter, reason in refused.items():
            with pytest.raises(UnsupportedFeatureError) as excinfo:
                getattr(dialect, formatter)(None)
            assert excinfo.value.feature_name == formatter, reason

    def test_the_two_families_with_no_gated_switch_are_declined(self):
        """The families absent from ``_TYPE_CAPABILITIES`` are still answered.

        ``ddl`` is not advertised, and no operational-statistics family has a
        true switch here; the classification above is what records why rather
        than letting the absence look like an oversight.
        """
        assert "ddl" not in introspect_cli.INTROSPECT_TYPES
        assert all(
            answer is False
            for answer in FAMILY_ANSWERS[OperationalStatsIntrospectionSupport].values()
        )
        assert FAMILY_ANSWERS[DdlExtractionIntrospectionSupport] == {
            "supports_ddl_extraction": False,
            "supports_ddl_extraction_native": False,
        }


class TestTheAsyncPath:
    """The second dispatch chain must ask the same question the first one does."""

    @pytest.mark.parametrize(
        "command, method, args_kwargs, result, expected",
        [
            ("unused-indexes", "list_unused_indexes", {}, [], ((), {"schema": "my_dataset"})),
            ("table-stats", "list_table_usage_stats", {}, [], ((), {"schema": "my_dataset"})),
            ("runtime", "list_runtime_metrics", {}, [], ((), {"schema": "my_dataset"})),
            ("index-stats", "list_index_usage_stats", {}, [], ((), {"schema": "my_dataset"})),
            (
                "column-profiles",
                "list_column_data_profiles",
                {"name": "orders"},
                [],
                (("orders",), {"schema": "my_dataset"}),
            ),
            (
                "value-samples",
                "sample_column_values",
                {"name": "orders", "column": "status"},
                [],
                (("orders", "status"), {"schema": "my_dataset"}),
            ),
            (
                "join-coverage",
                "estimate_join_coverage",
                {
                    "name": "orders",
                    "column": "buyer_id",
                    "right_table": "users",
                    "right_column": "id",
                },
                JoinCoverage(
                    left_table="orders",
                    left_column="buyer_id",
                    right_table="users",
                    right_column="id",
                    left_coverage=1.0,
                    right_coverage=0.75,
                ),
                (("orders", "buyer_id", "users", "id"), {"schema": "my_dataset"}),
            ),
            (
                "dependencies",
                "list_object_dependencies",
                {"name": "orders"},
                [],
                ((), {"object_name": "orders", "schema": "my_dataset"}),
            ),
            (
                "database",
                "get_database_info",
                {},
                _IntrospectionDatabaseInfo(),
                ((), {}),
            ),
            (
                "partitions",
                "get_partition_state",
                {"name": "orders"},
                PartitionState(
                    scheme=PartitionScheme.RANGE,
                    bounds=(PartitionBound(name="20260101"),),
                ),
                (("orders",), {"schema": "my_dataset"}),
            ),
            (
                "routines",
                "list_routines",
                {},
                [],
                ((), {"schema": "my_dataset"}),
            ),
            (
                "routines",
                "get_routine_info",
                {"name": "add_one"},
                BigQueryRoutineInfo(routine_name="add_one", routine_type="FUNCTION"),
                (("add_one",), {"schema": "my_dataset"}),
            ),
        ],
    )
    def test_the_async_branch_calls_the_same_method_with_the_same_arguments(
        self, command, method, args_kwargs, result, expected, monkeypatch
    ):
        # ``result`` is not ``[]`` everywhere: the row families answer a
        # record or ``None`` for "no measurement", and a stub that returned
        # an empty list there would send the branch down the display path
        # instead of the call it is being asked to reach.
        introspector = _AsyncRecordingIntrospector({method: result})

        _run_async(
            monkeypatch,
            introspector,
            _args(command, **args_kwargs, use_async=True),
            gate_open=True,
        )

        assert introspector.calls == [(method, expected[0], expected[1])]

    def test_the_async_profile_says_the_scan_is_billed(self, monkeypatch, capsys):
        profile = ColumnDataProfile(
            table_name="orders",
            column_name="status",
            row_count=100,
            source="aggregate",
        )
        introspector = _AsyncRecordingIntrospector({"list_column_data_profiles": [profile]})

        _run_async(monkeypatch, introspector, _args("column-profiles", "orders", use_async=True))

        assert "bills by bytes read" in capsys.readouterr().err


class TestTheTypeSurfaceExtension:
    def test_the_advertised_surface_is_fifteen_types(self):
        """The list the CLI's README states: the five listings, the project,
        routines and partitions questions, the five declined families and the
        three that read the rows."""
        assert len(introspect_cli.INTROSPECT_TYPES) == 15
        for name in CATALOGUE_FAMILIES:
            assert name in introspect_cli.INTROSPECT_TYPES

    def test_the_view_types_have_one_definition(self):
        """``include_views=False`` and the table-type map name the same views.

        The dialect mixin excludes what ``_VIEW_TYPES`` names when a caller
        does not ask for views; the introspector maps what its ``_TABLE_TYPE_MAP``
        calls a view. Two spellings drifting apart means one of the two answers
        a question the other does not: a ``MATERIALIZED VIEW`` the mixin stopped
        excluding would be listed as a table, and one the map stopped mapping
        would drop out of ``include_views=True``. The constant has one
        definition in the introspector and the mixin imports it, so this
        asserts the coupling rather than hoping for it.
        """
        from rhosocial.activerecord.backend.impl.bigquery.introspection.introspector import (
            _TABLE_TYPE_MAP,
        )

        mapped = {
            spelling
            for spelling, member in _TABLE_TYPE_MAP.items()
            if member is TableType.VIEW or member is TableType.MATERIALIZED_VIEW
        }
        assert mapped == set(mixins_introspection._VIEW_TYPES)

    def test_the_type_list_is_the_capability_table(self):
        assert list(introspect_cli._TYPE_CAPABILITIES) == list(introspect_cli.INTROSPECT_TYPES)

    def test_each_new_family_has_an_entry_naming_a_probe(self):
        for command, switch in NEW_FAMILIES.items():
            assert introspect_cli._TYPE_CAPABILITIES[command] == switch
            assert hasattr(BigQueryDialect, switch), command

    def test_every_type_has_a_branch_in_both_paths(self):
        """A type with no branch prints nothing and exits 0 -- the worst shape."""
        # Both runners read the same question table, so the question map is
        # where a missing branch would show up: an unlisted command falls
        # through to a KeyError rather than a silently empty run.
        questions = introspect_cli._questions(_args("tables"))
        for name in introspect_cli.INTROSPECT_TYPES:
            assert name in questions, name

    def test_every_type_is_registered_as_a_command(self):
        from rhosocial.activerecord.backend.impl.bigquery.cli import COMMAND_NAMES

        assert set(introspect_cli.INTROSPECT_TYPES) <= set(COMMAND_NAMES)
        for name in introspect_cli.INTROSPECT_TYPES:
            assert introspect_cli.get_handler(name) is introspect_cli.handle
        assert "info" in COMMAND_NAMES

    def test_help_lists_every_type(self, capsys):
        root = argparse.ArgumentParser()
        introspect_cli.create_parser(root.add_subparsers())
        with pytest.raises(SystemExit):
            root.parse_args(["--help"])
        out = capsys.readouterr().out
        for name in introspect_cli.INTROSPECT_TYPES:
            assert name in out
