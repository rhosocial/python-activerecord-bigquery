# src/rhosocial/activerecord/backend/impl/bigquery/cli/__init__.py
"""BigQuery CLI: subcommand registration and handler lookup.

The package's shape follows the other backends' small CLIs: ``__main__.py``
parses, this module registers and routes, and each subcommand module owns
its parser and its handler. There are five kinds of subcommand:

* ``info``, which connects to nothing;
* ``query`` and the five ``named-*`` commands, whose SQL-facing side is
  shared with the other backends and whose adapter lives here;
* ``status``, which connects and reports the families BigQuery can answer
  (client settings, recent job aggregates, logical storage, datasets);
* ``partition``, which plans and applies the eight partition lifecycle
  intents from the backend's own suggestions, reporting the plan before
  anything runs;
* the fifteen introspection families, which are top-level subcommands
  rather than one ``introspect`` command with a type argument -- the names
  predate any grouping and existing callers spell them directly. They all
  live in :mod:`~.introspect`, so this module routes their names there.
"""

#: The subcommands the package defines. ``__main__`` names them when a run
#: specifies none.
#:
#: The introspection names are derived from the introspect module's own
#: list rather than restated here, so adding a family to the mapping there
#: and forgetting it here cannot happen -- an unlisted subcommand still
#: parses but exits with "unknown command" in ``get_handler``, which is the
#: wrong error for a registered one.
from .introspect import INTROSPECT_TYPES as _INTROSPECT_COMMAND_NAMES  # noqa: E402

#: Subcommands this module routes to a module of their own.
_COMMAND_MODULES = {
    "query": ".query",
    "status": ".status",
    "partition": ".partition",
    "named-expression": ".named_expression",
    "named-procedure": ".named_procedure",
    "named-procedure-graph": ".named_procedure_graph",
    "named-migration": ".named_migration",
    "named-connection": ".named_connection",
}

#: All subcommands this package defines, in the order ``--help`` should read
#: them: the connection-free report, the SQL-facing commands, the partition
#: lifecycle group, then the introspection families.
COMMAND_NAMES = [
    "info",
    "query",
    "status",
    "named-expression",
    "named-procedure",
    "named-procedure-graph",
    "named-migration",
    "named-connection",
    "partition",
] + list(_INTROSPECT_COMMAND_NAMES)


def register_commands(subparsers):
    """Register all subcommands.

    Args:
        subparsers: The parser's subcommand group.
    """
    from .info import create_parser as info_parser
    from .introspect import create_parser as introspect_parser
    from .named_connection import create_parser as named_connection_parser
    from .named_expression import create_parser as named_expression_parser
    from .named_migration import create_parser as named_migration_parser
    from .named_procedure import create_parser as named_procedure_parser
    from .named_procedure_graph import create_parser as named_procedure_graph_parser
    from .partition import create_parser as partition_parser
    from .query import create_parser as query_parser
    from .status import create_parser as status_parser

    info_parser(subparsers)
    query_parser(subparsers)
    status_parser(subparsers)
    partition_parser(subparsers)
    named_expression_parser(subparsers)
    named_procedure_parser(subparsers)
    named_procedure_graph_parser(subparsers)
    named_migration_parser(subparsers)
    named_connection_parser(subparsers)
    introspect_parser(subparsers)


def get_handler(command_name: str):
    """Return the handler function for a subcommand.

    Args:
        command_name: The subcommand as spelled on the command line.

    Returns:
        The ``handle(args)`` entry point for that command.

    Raises:
        SystemExit: The name is not a command this package defines.
    """
    import importlib
    import sys

    from .introspect import get_handler as introspect_handler

    if command_name == "info":
        from .info import handle as info_handle

        return info_handle

    module_name = _COMMAND_MODULES.get(command_name)
    if module_name is not None:
        module = importlib.import_module(module_name, __name__)
        return module.handle

    if command_name not in COMMAND_NAMES:
        print(
            f"Error: unknown command {command_name!r}: "
            f"expected one of {', '.join(COMMAND_NAMES)}",
            file=sys.stderr,
        )
        sys.exit(1)
    return introspect_handler(command_name)


__all__ = ["COMMAND_NAMES", "register_commands", "get_handler"]
