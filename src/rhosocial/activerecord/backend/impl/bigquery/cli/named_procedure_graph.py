# src/rhosocial/activerecord/backend/impl/bigquery/cli/named_procedure_graph.py
"""named-procedure-graph subcommand - Adapter for the shared CLI helper.

named-procedure-graph needs connection arguments, output arguments and
``--rich-ascii``; the shared parser takes all three from a parent parser.

The sync factory returns a connected backend because the core handler reads
its dialect even on the async path. The async factory returns an unconnected
backend; core awaits ``connect()`` itself before running the graph.
"""

from rhosocial.activerecord.backend.impl.bigquery.backend.async_backend import (
    AsyncBigQueryBackend,
)
from rhosocial.activerecord.backend.impl.bigquery.backend.backend import BigQueryBackend

from .connection import create_connection_parent_parser, resolve_connection_config_from_args
from .output import create_provider


def create_parser(subparsers):
    """Create the named-procedure-graph subcommand parser.

    Reuses the shared ``create_named_procedure_graph_parser``, passing a
    parent parser containing only connection and output arguments.
    """
    from rhosocial.activerecord.backend.named_expression.cli_procedure_graph import (
        create_named_procedure_graph_parser,
    )

    local_parent = create_connection_parent_parser()

    npg_epilog = """Examples:
  # Execute a procedure graph with parameters
  %(prog)s myapp.graphs.monthly_report \\
    --project my-project --dataset my_dataset --params '{"month": "2026-03"}'

  # Show the graph structure (waves)
  %(prog)s myapp.graphs.monthly_report --describe

  # Validate the graph
  %(prog)s myapp.graphs.monthly_report --validate

  # Preview the execution plan
  %(prog)s myapp.graphs.monthly_report \\
    --project my-project --dataset my_dataset --dry-run --params '{"month": "2026-03"}'

  # List the procedure graphs in a module
  %(prog)s myapp.graphs --list
"""
    return create_named_procedure_graph_parser(subparsers, local_parent, epilog=npg_epilog)


def handle(args):
    """Handle the named-procedure-graph subcommand."""
    from rhosocial.activerecord.backend.named_expression.cli_procedure_graph import (
        handle_named_procedure_graph as handle_npg,
    )

    provider = create_provider(args.output, ascii_borders=args.rich_ascii)

    backend = None

    def backend_factory():
        nonlocal backend
        config = resolve_connection_config_from_args(args)
        backend = BigQueryBackend(connection_config=config)
        backend.connect()
        backend.introspect_and_adapt()
        return backend

    def disconnect():
        if backend and getattr(backend, "_client", None):
            backend.disconnect()

    is_async = getattr(args, "is_async", False)
    if is_async:
        async_backend = None

        def backend_async_factory():
            nonlocal async_backend
            config = resolve_connection_config_from_args(args)
            async_backend = AsyncBigQueryBackend(connection_config=config)
            return async_backend

        async def disconnect_async():
            if async_backend and getattr(async_backend, "_client", None):
                await async_backend.disconnect()

        handle_npg(
            args,
            provider,
            backend_factory=backend_factory,
            disconnect=disconnect,
            backend_async_factory=backend_async_factory,
            disconnect_async=disconnect_async,
        )
        return

    handle_npg(
        args,
        provider,
        backend_factory=backend_factory,
        disconnect=disconnect,
    )
