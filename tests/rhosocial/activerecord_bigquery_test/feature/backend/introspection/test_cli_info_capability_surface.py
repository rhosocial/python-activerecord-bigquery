# tests/rhosocial/activerecord_bigquery_test/feature/backend/introspection/test_cli_info_capability_surface.py
"""``info`` carries, and renders, the framework's capability surface.

The surface is produced by the framework from the dialect class alone, so
these tests also pin that the report is assembled offline: nothing here
constructs a connection, and the expected content is derived by calling the
same framework helpers the command calls.

The rendering half checks the contract the layout depends on: body lines reach
the console verbatim (alignment columns intact, markup disabled), while the
section and layer titles are the only styled text.
"""

import json

from rhosocial.activerecord.backend.dialect.capability_surface import (
    render_support_lines,
)

from rhosocial.activerecord.backend.impl.bigquery.cli import info as cli_info


def _args(**overrides):
    """Minimal namespace shaped like the parsed ``info`` options."""
    options = {"output": "json", "verbose": 0, "rich_ascii": False}
    options.update(overrides)
    return type("Args", (), options)()


class _RecordingConsole:
    """Stands in for a rich console, remembering every print call."""

    def __init__(self):
        self.calls = []

    def print(self, *args, **kwargs):
        self.calls.append((args, kwargs))


def test_info_reports_the_capability_surface(capsys):
    report = cli_info.handle(_args())
    printed = json.loads(capsys.readouterr().out)

    assert "capability_surface" in printed
    surface = printed["capability_surface"]
    assert surface["target"] == "bigquery"
    assert surface["totals"]["groups"] == len(surface["groups"])
    assert surface["totals"]["groups"] == (
        len(surface["generic_groups"]) + len(surface["specific_groups"])
    )

    # The addition leaves the existing report untouched.
    assert {
        "database",
        "server",
        "features",
        "capabilities",
        "suggestions",
        "protocols",
    } <= set(report)


def test_surface_needs_no_connection():
    """``describe_dialect`` is fed the class, not a live backend."""
    from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

    report = cli_info.handle(_args())
    assert report["server"]["connected"] is False
    assert report["capability_surface"]["dialect_class"] == BigQueryDialect.__name__


def test_body_lines_are_printed_verbatim_without_markup():
    report = cli_info.handle(_args())
    lines = render_support_lines(report["capability_surface"], 0)
    console = _RecordingConsole()

    cli_info._display_capability_surface(console, report, 0)

    printed_body = [args[0] for args, kwargs in console.calls if kwargs.get("markup") is False]
    expected_body = [line for line in lines if line.startswith(" ")]
    assert printed_body == expected_body
    assert expected_body  # group and member rows, not just the section titles

    styled = [args[0] for args, kwargs in console.calls if args and "[bold" in args[0]]
    assert "[bold underline]Capability Groups (support degree):[/bold underline]" in styled


def test_verbose_two_prints_member_rows_with_their_provider():
    report = cli_info.handle(_args(verbose=2))
    console = _RecordingConsole()

    cli_info._display_capability_surface(console, report, 2)

    member_rows = [
        args[0]
        for args, kwargs in console.calls
        if args and args[0].startswith("        ") and "<-" in args[0]
    ]
    assert member_rows
    assert all("<- " in row for row in member_rows)
    assert any("supports_advanced_grouping" in row for row in member_rows)
