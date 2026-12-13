# src/rhosocial/activerecord/backend/impl/bigquery/cli/named_procedure.py
"""named-procedure subcommand - Adapter for the shared CLI helper.

named-procedure needs connection arguments, output arguments and
``--rich-ascii``; the shared parser takes all three from a parent parser.

The sync factory returns a connected backend, because the core handler uses
it directly. The async factory returns an unconnected one: core awaits
``connect()`` itself before running the procedure.
"""

from rhosocial.activerecord.backend.impl.bigquery.backend.async_backend import (
    AsyncBigQueryBackend,
)
from rhosocial.activerecord.backend.impl.bigquery.backend.backend import BigQueryBackend

from .connection import create_connection_parent_parser, resolve_connection_config_from_args
from .output import create_provider


def create_parser(subparsers):
    """Create the named-procedure subcommand parser.

    Reuses the shared ``create_named_procedure_parser``, passing a parent
    parser containing only connection and output arguments.
    """
    from rhosocial.activerecord.backend.named_expression.cli_procedure import (
        create_named_procedure_parser,
    )

    local_parent = create_connection_parent_parser()

    np_epilog = """Examples:
  # Execute a named procedure
  %(prog)s myapp.procedures.monthly_report \\
    --project my-project --dataset my_dataset --param month=2026-03

  # Show the signature without executing
  %(prog)s myapp.procedures.monthly_report --describe

  # Preview the execution plan
  %(prog)s myapp.procedures.monthly_report \\
    --project my-project --dataset my_dataset --dry-run --param month=2026-03

  # List the procedures in a module
  %(prog)s myapp.procedures --list

  # Execute with step transaction mode
  %(prog)s myapp.procedures.monthly_report \\
    --project my-project --dataset my_dataset --param month=2026-03 --transaction step

  # Execute asynchronously
  %(prog)s myapp.procedures.monthly_report \\
    --project my-project --dataset my_dataset --param month=2026-03 --async
"""
    return create_named_procedure_parser(subparsers, local_parent, epilog=np_epilog)


def handle(args):
    """Handle the named-procedure subcommand."""
    from rhosocial.activerecord.backend.named_expression.cli_procedure import (
        handle_named_procedure as handle_np,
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

        handle_np(
            args,
            provider,
            backend_factory=backend_factory,
            disconnect=disconnect,
            backend_async_factory=backend_async_factory,
            disconnect_async=disconnect_async,
        )
        return

    handle_np(
        args,
        provider,
        backend_factory=backend_factory,
        disconnect=disconnect,
    )
