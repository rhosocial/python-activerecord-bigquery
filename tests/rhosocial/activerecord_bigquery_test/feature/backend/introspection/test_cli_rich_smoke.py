# tests/rhosocial/activerecord_bigquery_test/feature/backend/introspection/test_cli_rich_smoke.py
"""The with-rich side of the CLI output split: rendering happened, and nothing else.

Every other CLI test asks what the bytes say -- JSON values, CSV rows, error
messages -- and those live on the no-rich side (``support.rich_env.no_rich``),
because without rich the text *is* the deliverable. Here the subject is only
the rendering: when rich is installed the command must use it, and the
observable proof is styled output (ANSI) for a report and a bordered table for
a listing. Nothing here pins a value, a column name or a sentence: a console
lays a table out to its own width and truncates wide cells, so a cell read out
of it is not a stable claim.

BigQuery's CLI has two notable surfaces: the connection-free ``info`` report
and the introspection families (``tables`` is the listing that stands for
them). One style test each, which is what keeps this file a smoke set rather
than a second copy of the content suite.
"""

import pytest

from rhosocial.activerecord.backend.impl.bigquery.__main__ import main
from rhosocial.activerecord.backend.impl.bigquery.cli import introspect as cli_introspect
from rhosocial.activerecord.backend.introspection.types import (
    IntrospectionTableInfo,
    TableType,
)
from support.rich_env import requires_rich

#: Styled reports render through a console that is forced to a terminal, so a
#: captured stdout carries ANSI escapes when the styling ran.
ANSI = "\x1b["
#: A rich table draws its top frame and a horizontal rule in box-drawing glyphs.
BOX = {"┌", "─"}

pytestmark = requires_rich


class _FakeIntrospector:
    """Answers the one listing the smoke renders."""

    def __init__(self):
        self.calls = []

    def list_tables(self, schema=None, include_system=False):
        self.calls.append(("list_tables", schema, include_system))
        return [
            IntrospectionTableInfo(
                name="orders",
                schema=schema,
                table_type=TableType.BASE_TABLE,
            ),
            IntrospectionTableInfo(
                name="recent_orders",
                schema=schema,
                table_type=TableType.VIEW,
            ),
        ]


class _FakeBackend:
    """A backend whose introspector is canned and whose client is a sentinel."""

    def __init__(self, connection_config=None):
        self.introspector = _FakeIntrospector()
        self._client = object()

    def connect(self):
        pass

    def disconnect(self):
        pass


@pytest.fixture
def faked_backend(monkeypatch):
    """Patch the CLI's one construction site to the fake backend."""
    backend = _FakeBackend()

    def _fake_build_backend(args):
        return backend

    monkeypatch.setattr(cli_introspect, "_build_backend", _fake_build_backend)
    return backend


def _run(argv):
    """Run the CLI entry point with *argv*, as a subprocess would."""
    import sys

    old_argv = sys.argv
    sys.argv = ["rhosocial-activerecord-bigquery"] + argv
    try:
        main()
    finally:
        sys.argv = old_argv


def test_info_renders_styled_text(capsys):
    """``info`` puts a styled report on the console, not the JSON fallback."""
    _run(["info"])
    out = capsys.readouterr().out
    assert ANSI in out, "a styled report was expected:\n" + out


def test_introspect_renders_a_table(faked_backend, capsys):
    """The listing's default format is a bordered table, not the JSON fallback."""
    _run(["tables"])
    out = capsys.readouterr().out
    assert BOX <= set(out), "a rich table was expected:\n" + out
