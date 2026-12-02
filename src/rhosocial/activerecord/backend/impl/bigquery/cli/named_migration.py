# src/rhosocial/activerecord/backend/impl/bigquery/cli/named_migration.py
"""named-migration subcommand - Adapter for the shared CLI helper.

named-migration needs connection arguments, output arguments and
``--rich-ascii``; the shared parser takes all three from a parent parser.

The sync factory returns a connected backend because the core handler uses
it directly. The async factory returns an unconnected one: core awaits
``connect()`` itself. Its async disconnect receives the backend as an
argument, which is what core passes.
"""

from rhosocial.activerecord.backend.impl.bigquery.backend.async_backend import (
    AsyncBigQueryBackend,
)
from rhosocial.activerecord.backend.impl.bigquery.backend.backend import BigQueryBackend

from .connection import create_connection_parent_parser, resolve_connection_config_from_args
from .output import create_provider


def create_parser(subparsers):
    """Create the named-migration subcommand parser.

    Provides connection and output arguments via a parent parser.
    """
    from rhosocial.activerecord.backend.migration.cli import create_named_migration_parser

    local_parent = create_connection_parent_parser()

    nm_epilog = """Examples:
  # Apply a migration
  %(prog)s myapp.migrations.v001.CreateUsersTable \\
    --project my-project --dataset my_dataset --direction up

  # Roll back
  %(prog)s myapp.migrations.v001.CreateUsersTable \\
    --project my-project --dataset my_dataset --direction down

  # Apply with a record store
  %(prog)s myapp.migrations.v001.CreateUsersTable \\
    --project my-project --dataset my_dataset --record-store ./migrations.json

  # Dry-run
  %(prog)s myapp.migrations.v001.CreateUsersTable \\
    --project my-project --dataset my_dataset --direction up --dry-run

  # Apply asynchronously
  %(prog)s myapp.migrations.v001.CreateUsersTable \\
    --project my-project --dataset my_dataset --direction up --async

  # Pass a parameter to the migration
  %(prog)s myapp.migrations.v001.CreateUsersTable --param table_name=custom_table

  # List the migrations in a module
  %(prog)s myapp.migrations --list

  # Describe a migration
  %(prog)s myapp.migrations.v001.CreateUsersTable --describe

  # Batch: apply all pending migrations in a module
  %(prog)s myapp.migrations --all --record-store ./migrations.json

  # Batch: dry-run all pending migrations
  %(prog)s myapp.migrations --all --record-store ./migrations.json --dry-run

  # Batch: roll back all applied migrations
  %(prog)s myapp.migrations --all --record-store ./migrations.json --direction down

  # Batch: wrap all migrations in a single transaction
  %(prog)s myapp.migrations --all --record-store ./migrations.json --single-transaction
"""
    return create_named_migration_parser(subparsers, local_parent, epilog=nm_epilog)


def handle(args):
    """Handle the named-migration subcommand."""
    from rhosocial.activerecord.backend.migration.cli import handle_named_migration as handle_nm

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

        async def disconnect_async(backend_to_close):
            if backend_to_close and getattr(backend_to_close, "_client", None):
                await backend_to_close.disconnect()

        handle_nm(
            args,
            provider,
            backend_factory=backend_factory,
            disconnect=disconnect,
            backend_async_factory=backend_async_factory,
            disconnect_async=disconnect_async,
        )
        return

    handle_nm(
        args,
        provider,
        backend_factory=backend_factory,
        disconnect=disconnect,
    )
