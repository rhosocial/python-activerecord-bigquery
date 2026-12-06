# src/rhosocial/activerecord/backend/impl/bigquery/cli/partition.py
"""partition subcommand - Plan and apply a partition lifecycle intent.

Eight intents, one shared request object, one outcome surface -- the same
shapes the shared group already speaks. The parser here mirrors
``rhosocial.activerecord.cli.commands.partition`` over this CLI's own
connection arguments, and the parsed flags are still mapped by core's
``build_request`` -- one mapping, not one per backend. The flag names and
their ``dest`` are therefore the shared group's, so a command line written
for one reads the same on the other.

What an intent answers here is the backend's own suggestion layer, not a
judgement this parser made. ``build`` renders the table-level ``PARTITION
BY`` / ``CLUSTER BY`` clause BigQuery declares partitioning with --
``--definition`` carries the partition expression (``DATE(ts)``,
``RANGE_BUCKET(...)``) and ``--cluster-key`` the clustering columns, which
are separate arguments of the clause and are never read off ``--key`` --
and ``table_drop`` renders ``DROP TABLE``, because dropping the table is the
only way to remove the declaration. The other six intents report the refusal
with the alternatives BigQuery does offer: predicate DML for add and drop,
the partition-expiration table option for retention, a rebuild for
``table_alter``, separate tables or ``CREATE OR REPLACE TABLE`` for split
and merge. None of them is screened out here, so the report is the backend's
answer rather than a guess.

This module does not build the schema-change context itself. A backend
module that reached into the ActiveRecord layer would violate the one-way
dependency the layering rules enforce -- the application layer is invisible
to backends -- so the plan, the ``--yes`` gate and the report stay in the
shared group's handlers, and this module supplies what a BigQuery terminal
adds: the connection, the backend, and the flags. The context is created
over *this* backend from there, through the same model accessor the shared
CLI uses for a model's own connection.

Two spellings differ from the other subcommands on purpose. The intents are
parsed into ``intent`` rather than into ``command``, because this CLI's top
level already owns ``command`` to dispatch the subcommand and the intent
overwriting it would send ``get_handler`` the intent's name instead of
``partition``; the shared group's place for the intent is restored where the
invocation is handed to it. The ``--async`` pair is offered like the other
connection flags: the shared group's asynchronous handler used to await a
*synchronous* context's return and die at the first write, so the spelling
was left out rather than advertised; core now builds an asynchronous context
for that path, and this module hands it the asynchronous backend the same way
it hands the synchronous one.

Nothing here is adapted from a server, either: ``introspect_and_adapt()``
adjusts no dialect fact on this backend, so the capability switches the plan
reads are declared ones -- which is also why a dry run connects to nothing
at all, and a live run opens the connection once and closes it on the way
out.
"""

import argparse
import asyncio
import sys
from typing import Any, Dict, NamedTuple, Tuple

from rhosocial.activerecord.backend.errors import ConnectionError, QueryError
from rhosocial.activerecord.cli.commands.partition import (
    ASYNC_HANDLERS,
    INTENTS,
    SYNC_HANDLERS,
    build_request,
)
from rhosocial.activerecord.cli.errors import CLIError

from rhosocial.activerecord.backend.impl.bigquery.backend.async_backend import (
    AsyncBigQueryBackend,
)
from rhosocial.activerecord.backend.impl.bigquery.backend.backend import BigQueryBackend

from .connection import add_connection_args, resolve_connection_config_from_args
from .output import OUTPUT_CHOICES

#: The intents whose execution changes partitioning that already exists.
#: These are the ones the ``--yes`` gate applies to -- core's split, not a
#: second vocabulary: the shared group spells its destructive verbs once, and
#: this command only gives them a flag.
_DESTRUCTIVE_INTENTS = frozenset(
    {"drop", "split", "merge", "retention", "table_alter", "table_drop"}
)

#: What each intent does, in the words ``--help`` shows for it.
_INTENT_HELP = {
    "build": "Declare a partitioned table at CREATE time",
    "add": "Add a partition to an existing table",
    "drop": "Drop partitions from an existing table",
    "split": "Split one partition into replacements",
    "merge": "Merge adjacent partitions",
    "retention": "Retire partitions older than a cutoff",
    "table_alter": "Alter the table's partitioning scheme",
    "table_drop": "Drop the whole partitioned table",
}


class _Word(NamedTuple):
    """One argument: its flag spellings and its argparse keyword arguments."""

    flags: Tuple[str, ...]
    kwargs: Dict[str, Any]


#: The words each intent adds beyond the shared ``--strategy`` / ``--table`` /
#: ``--dry-run``. Every destination is the name core's ``build_request`` reads
#: the request from, which is what lets the mapping be reused instead of
#: restated; a flag renamed here without being renamed there would parse
#: cleanly and then silently drop its value.
_INTENT_WORDS: Dict[str, Tuple[_Word, ...]] = {
    "build": (
        _Word(
            ("--key",),
            {
                "action": "append",
                "default": None,
                "metavar": "COLUMN",
                "help": "A partition key column (repeatable)",
            },
        ),
        _Word(
            ("--definition",),
            {
                "action": "append",
                "default": None,
                "metavar": "TEXT",
                "help": "A partition definition (repeatable)",
            },
        ),
        _Word(
            ("--count",),
            {
                "default": None,
                "type": int,
                "metavar": "N",
                "help": "Partition count (HASH / KEY)",
            },
        ),
        _Word(
            ("--subpartition-by",),
            {"default": None, "metavar": "WORD", "help": "Subpartition strategy (HASH / KEY)"},
        ),
        _Word(
            ("--subpartition-count",),
            {"default": None, "type": int, "metavar": "N", "help": "Subpartition count"},
        ),
        _Word(
            ("--interval",),
            {"default": None, "metavar": "TEXT", "help": "Interval expression (INTERVAL)"},
        ),
        _Word(
            ("--cluster-key",),
            {
                "action": "append",
                "default": None,
                "metavar": "COLUMN",
                "help": "A clustering key column (repeatable)",
            },
        ),
        _Word(
            ("--source",),
            {"default": None, "metavar": "NAME", "help": "Reference constraint (REFERENCE)"},
        ),
    ),
    "add": (
        _Word(
            ("--definition",),
            {
                "action": "append",
                "default": None,
                "metavar": "TEXT",
                "help": "A partition definition (repeatable)",
            },
        ),
        _Word(
            ("--name",),
            {
                "action": "append",
                "default": None,
                "metavar": "NAME",
                "help": "A partition name (repeatable)",
            },
        ),
        _Word(
            ("--subpartition-by",),
            {"default": None, "metavar": "WORD", "help": "Subpartition strategy"},
        ),
        _Word(
            ("--subpartition-count",),
            {"default": None, "type": int, "metavar": "N", "help": "Subpartition count"},
        ),
    ),
    "drop": (
        _Word(
            ("--name",),
            {
                "action": "append",
                "default": None,
                "metavar": "NAME",
                "help": "A partition name (repeatable)",
            },
        ),
    ),
    "split": (
        _Word(
            ("--source",),
            {"default": None, "metavar": "NAME", "help": "The partition to split"},
        ),
        _Word(
            ("--target",),
            {
                "action": "append",
                "default": None,
                "metavar": "TEXT",
                "help": "A replacement boundary (repeatable)",
            },
        ),
    ),
    "merge": (
        _Word(
            ("--source",),
            {"default": None, "metavar": "NAME", "help": "The first partition to merge"},
        ),
        _Word(
            ("--target",),
            {
                "action": "append",
                "default": None,
                "metavar": "TEXT",
                "help": "A boundary (repeatable)",
            },
        ),
    ),
    "retention": (
        _Word(
            ("--definition",),
            {
                "action": "append",
                "default": None,
                "metavar": "TEXT",
                "help": "A partition boundary (repeatable)",
            },
        ),
        _Word(
            ("--cutoff",),
            {"default": None, "metavar": "TEXT", "help": "The cutoff value"},
        ),
    ),
    "table_alter": (
        _Word(
            ("--mode",),
            {
                "default": None,
                "metavar": "WORD",
                "help": "The table-wide mode (remove / coalesce / reorganize)",
            },
        ),
        _Word(
            ("--count",),
            {"default": None, "type": int, "metavar": "N", "help": "Target count"},
        ),
    ),
    "table_drop": (),
}


def create_parser(subparsers):
    """Create the partition subcommand parser and its eight intents.

    One subparser per intent, each carrying the connection flags, the shared
    ``--strategy`` / ``--table`` / ``--dry-run`` words, the gate the
    destructive intents need, and that intent's own words. The intents and
    their words are core's: the list is imported rather than restated, so an
    intent core adds is offered here by the same edit.
    """
    parser = subparsers.add_parser(
        "partition",
        help="Plan and apply a partition lifecycle intent",
        epilog="""Examples:
  # Render the PARTITION BY / CLUSTER BY clause for a new table, writing nothing
  %(prog)s build --strategy RANGE --table events --definition "DATE(ts)" \\
    --cluster-key tenant --dry-run --project my-project --dataset my_dataset

  # Remove the table's partitioning -- dropping the table is the only way
  %(prog)s table_drop --strategy RANGE --table events --yes \\
    --project my-project --dataset my_dataset

  # An intent BigQuery has no mechanism for reports the refusal
  %(prog)s drop --strategy RANGE --table events --name p0 \\
    --project my-project --dataset my_dataset

  # Using environment variables for connection
  export BIGQUERY_PROJECT=my-project BIGQUERY_DATASET=my_dataset
  %(prog)s build --strategy RANGE --table events --definition "DATE(ts)"

  # Against a local emulator
  %(prog)s build --strategy RANGE --table events --definition "DATE(ts)" \\
    --project test --dataset test_dataset --api-endpoint http://localhost:9050

A destructive intent (drop, split, merge, retention, table_alter,
table_drop) changes partitioning that already exists, so it refuses to run
without --yes: this CLI is driven by scripts, and an invocation that would
change live partitioning has to say so.
""",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    intents = parser.add_subparsers(dest="intent", help="Available partition intents")

    def _add_common(intent, name: str) -> None:
        """The words every intent reads, whatever the verb."""
        add_connection_args(intent)
        intent.add_argument(
            "-o",
            "--output",
            choices=OUTPUT_CHOICES,
            default="table",
            help="Output format. The plan is a report rather than a record table, "
            'so "json" carries the same content structured and every other choice '
            "prints it as text",
        )
        intent.add_argument(
            "--strategy",
            required=True,
            metavar="WORD",
            help=(
                "The partition scheme this intent speaks about (RANGE, LIST, HASH, "
                "KEY, RANGE COLUMNS, LIST COLUMNS, LINEAR HASH, LINEAR KEY, INTERVAL, "
                "REFERENCE, EXPRESSION)"
            ),
        )
        intent.add_argument(
            "--table",
            default=None,
            metavar="NAME",
            help="The table the intent addresses",
        )
        intent.add_argument(
            "--dry-run",
            action="store_true",
            help="Render the plan's statements without executing them",
        )
        if name in _DESTRUCTIVE_INTENTS:
            intent.add_argument(
                "--yes",
                action="store_true",
                help=(
                    "Confirm the change without prompting; required when the "
                    "terminal is not interactive"
                ),
            )

    for name in INTENTS:
        intent = intents.add_parser(name, help=_INTENT_HELP[name])
        _add_common(intent, name)
        for word in _INTENT_WORDS[name]:
            intent.add_argument(*word.flags, **word.kwargs)

    return parser


def handle(args):
    """Handle the partition subcommand."""
    if getattr(args, "intent", None) is None:
        print(
            "Error: Please specify a partition intent: " + ", ".join(INTENTS),
            file=sys.stderr,
        )
        sys.exit(1)

    config = resolve_connection_config_from_args(args)

    if getattr(args, "is_async", False):
        asyncio.run(_handle_partition_async(args, AsyncBigQueryBackend(connection_config=config)))
        return
    backend = BigQueryBackend(connection_config=config)
    _handle_partition(args, backend)


# ---------------------------------------------------------------------------
# Internal helper functions
# ---------------------------------------------------------------------------


class _BackendStandin:
    """The model half of the shared handler's runtime: a resolved backend.

    The shared CLI reaches a connection through a model, because the rest of
    its commands work on models; this command has a connection instead.
    Rather than build the schema-change context here -- which a backend must
    not reach into -- the shared handler is handed a model-shaped stand-in
    whose ``backend()`` is the one this CLI resolved from its flags.
    """

    def __init__(self, backend):
        self._backend = backend

    def backend(self):
        return self._backend


class _Invocation:
    """What the shared group's handlers read: the arguments, and the model.

    Two things are restated for the handover. The intent moves into
    ``command``: ``build_request`` and the confirmation gate read it from
    there, while this CLI's parser puts it in ``intent`` because the top level
    already owns ``command`` to dispatch the subcommand. And a dry run carries
    ``yes``: rendering is not writing, and the shared gate's ``--yes`` is the
    authorisation to render a destructive chain, so a plan of one is
    authorised without a terminal being asked. A live run keeps the flag
    exactly as the caller spelled it, and the shared group asks for it there.
    """

    def __init__(self, args, backend, is_async: bool = False):
        values = {**vars(args), "command": args.intent}
        if values.get("dry_run"):
            values["yes"] = True
        self.args = argparse.Namespace(**values)
        self.model = _BackendStandin(backend)
        # The shared group builds the schema-change context from this flag: a
        # stand-in without it hands the awaited path a *synchronous*
        # ``apply_change`` to await, which fails at the first write rather than
        # at the plan.
        self.is_async = is_async


def _handle_partition(args, backend: BigQueryBackend):
    """Plan, gate, apply and report through the shared group's handler.

    What this function adds to the shared handler is the connection
    everything is planned over. The request is mapped before that connection
    opens: a mistyped scheme word is a usage error, and a usage error must not
    need credentials to be reported -- the call is pure and the shared handler
    maps the same namespace again itself. A dry run then never connects at
    all -- the plan renders from the dialect alone, so it works without a
    project in front of it -- and a live run opens the connection once and
    closes it on the way out.
    """
    invocation = _Invocation(args, backend)
    try:
        build_request(invocation.args)
        if not args.dry_run:
            backend.connect()
        SYNC_HANDLERS["partition"](invocation)
    except (ConnectionError, QueryError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    except CLIError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        sys.exit(exc.exit_code)
    except Exception as exc:  # the CLI reports the failure; it does not recover
        print(f"Error during partition {args.intent}: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        if not args.dry_run and getattr(backend, "_client", None):
            backend.disconnect()


async def _handle_partition_async(args, backend: AsyncBigQueryBackend):
    """The async twin: same handover, awaited."""
    invocation = _Invocation(args, backend, is_async=True)
    try:
        build_request(invocation.args)
        if not args.dry_run:
            await backend.connect()
        await ASYNC_HANDLERS["partition"](invocation)
    except (ConnectionError, QueryError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    except CLIError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        sys.exit(exc.exit_code)
    except Exception as exc:  # the CLI reports the failure; it does not recover
        print(f"Error during partition {args.intent}: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        if not args.dry_run and getattr(backend, "_client", None):
            await backend.disconnect()


__all__ = ["create_parser", "handle"]
