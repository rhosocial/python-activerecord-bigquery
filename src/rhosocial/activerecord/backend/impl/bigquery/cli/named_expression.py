# src/rhosocial/activerecord/backend/impl/bigquery/cli/named_expression.py
"""named-expression subcommand - Adapter for the shared CLI helper.

named-expression needs connection arguments, output arguments and
``--rich-ascii``; the shared parser takes all three from a parent parser.
This module adds only what is BigQuery's own: ``--dialect-version``, which
lets a caller probe capability tags for a feature level other than the
backend's configured one.

The async factory hands the core handler an unconnected backend. Core
connects it before the first query; the adapter connects lazily on the first
execution, so ``--dry-run`` (which never executes) does not pay for a
connection it does not use.
"""

from rhosocial.activerecord.backend.options import ExecutionOptions

from rhosocial.activerecord.backend.impl.bigquery.backend.async_backend import (
    AsyncBigQueryBackend,
)
from rhosocial.activerecord.backend.impl.bigquery.backend.backend import BigQueryBackend

from .connection import create_connection_parent_parser, resolve_connection_config_from_args
from .output import create_provider


def create_parser(subparsers):
    """Create the named-expression subcommand parser.

    Reuses the shared ``create_named_expression_parser``, passing a parent
    parser containing only connection and output arguments.
    """
    from rhosocial.activerecord.backend.named_expression.cli import (
        create_named_expression_parser,
    )

    local_parent = create_connection_parent_parser()
    parser = create_named_expression_parser(subparsers, local_parent)
    parser.add_argument(
        "--dialect-version",
        default=None,
        help="BigQuery dialect feature level for capability probing (e.g. 3.0.0).",
    )
    return parser


def handle(args):
    """Handle the named-expression subcommand."""
    from rhosocial.activerecord.backend.named_expression.cli import (
        handle_named_expression as handle_ne,
    )

    from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

    provider = create_provider(args.output, ascii_borders=args.rich_ascii)

    def _get_requested_version():
        version = getattr(args, "dialect_version", None)
        if version:
            return tuple(int(part) for part in version.split("."))
        return None

    def _dataset_of(backend):
        return getattr(getattr(backend, "config", None), "dataset", None)

    def _dialect_of(backend):
        # A requested version is a standalone dialect -- probing tags for a
        # feature level the connection may not have. Without one, the
        # backend's own dialect is the answer, since it already carries the
        # configured dataset.
        version = _get_requested_version()
        if version:
            return BigQueryDialect(version=version, default_dataset=_dataset_of(backend))
        return backend.dialect

    def create_dialect():
        version = _get_requested_version()
        default_dataset = getattr(args, "dataset", None)
        if version:
            return BigQueryDialect(version=version, default_dataset=default_dataset)
        return BigQueryDialect(default_dataset=default_dataset)

    backend = None

    def backend_factory():
        nonlocal backend
        config = resolve_connection_config_from_args(args)
        backend = BigQueryBackend(connection_config=config)
        backend.connect()
        backend.introspect_and_adapt()
        return backend

    def get_dialect(b):
        return _dialect_of(b)

    def execute_query_by_name(sql, params, stmt_type):
        return backend.execute(sql, params, options=ExecutionOptions(stmt_type=stmt_type))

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

        async def get_dialect_async(b):
            return _dialect_of(b)

        async def execute_query_async(sql, params, stmt_type):
            # The core handler does not connect the async backend it was
            # handed; connect on first use so a dry run stays offline.
            if not getattr(async_backend, "_client", None):
                await async_backend.connect()
            return await async_backend.execute(
                sql, params, options=ExecutionOptions(stmt_type=stmt_type)
            )

        async def disconnect_async():
            if async_backend and getattr(async_backend, "_client", None):
                await async_backend.disconnect()

        handle_ne(
            args,
            provider,
            backend_factory=backend_factory,
            get_dialect=get_dialect,
            execute_query=execute_query_by_name,
            disconnect=disconnect,
            backend_async_factory=backend_async_factory,
            get_dialect_async=get_dialect_async,
            execute_query_async=execute_query_async,
            disconnect_async=disconnect_async,
            create_dialect=create_dialect,
        )
        return

    handle_ne(
        args,
        provider,
        backend_factory=backend_factory,
        get_dialect=get_dialect,
        execute_query=execute_query_by_name,
        disconnect=disconnect,
        create_dialect=create_dialect,
    )
