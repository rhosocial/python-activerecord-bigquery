# src/rhosocial/activerecord/backend/impl/bigquery/cli/status.py
"""status subcommand - Display the project's status report.

BigQuery is serverless, so this command reports the three families that have
an honest answer here -- the client-side connection settings, the project's
last-24-hours job aggregates and its logical storage totals -- plus the
dataset listing. It does not invent server variables, connection slots or a
user directory: those are IAM/service concepts, not catalog objects.

Both directions are offered: ``--async``/``--use-async`` runs the same
questions through ``AsyncBigQueryBackend``, and both create their status
introspector through ``backend.introspector.status``.
"""

import argparse
import asyncio
import json
import sys
from dataclasses import asdict, is_dataclass
from enum import Enum

from rhosocial.activerecord.backend.errors import ConnectionError, QueryError
from rhosocial.activerecord.backend.introspection.status import StatusCategory

from .connection import add_connection_args, resolve_connection_config_from_args
from .output import OUTPUT_CHOICES, RICH_AVAILABLE, create_provider

STATUS_TYPES = ["all", "config", "performance", "storage", "databases"]


def create_parser(subparsers):
    """Create the status subcommand parser."""
    parser = subparsers.add_parser(
        "status",
        help="Display the project's status overview",
        epilog="""Examples:
  # Show the complete report
  %(prog)s all --project my-project --dataset my_dataset

  # Show the client-side settings only
  %(prog)s config --project my-project

  # Show the last 24 hours' job aggregates
  %(prog)s performance --project my-project --location us

  # Show logical storage totals (needs a location)
  %(prog)s storage --project my-project --location us

  # Show the project's datasets
  %(prog)s databases --project my-project

  # Output as JSON, through the async backend
  %(prog)s all --project my-project --async -o json
""",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Output format (all, but 'all' type falls back to json for csv/tsv)
    parser.add_argument(
        "-o",
        "--output",
        choices=OUTPUT_CHOICES,
        default="table",
        help="Output format (default: table)",
    )

    # Connection arguments
    add_connection_args(parser)

    # Verbosity
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase verbosity for additional columns.",
    )

    # Rich display options
    parser.add_argument(
        "--rich-ascii",
        action="store_true",
        help="Use ASCII characters for rich table borders.",
    )

    # status-specific arguments
    parser.add_argument(
        "type",
        nargs="?",
        default="all",
        choices=STATUS_TYPES,
        help="Status type: all (default), config, performance, storage, databases",
    )

    return parser


def handle(args):
    """Handle the status subcommand."""
    provider = create_provider(args.output, ascii_borders=args.rich_ascii)

    if args.is_async:
        asyncio.run(_handle_status_async(args, provider))
    else:
        _handle_status_sync(args, provider)


def _create_backend(args, is_async):
    """Create the sync or async BigQuery backend from the parsed arguments."""
    from rhosocial.activerecord.backend.impl.bigquery.backend.async_backend import (
        AsyncBigQueryBackend,
    )
    from rhosocial.activerecord.backend.impl.bigquery.backend.backend import (
        BigQueryBackend,
    )

    config = resolve_connection_config_from_args(args)
    backend_class = AsyncBigQueryBackend if is_async else BigQueryBackend
    return backend_class(connection_config=config)


def _handle_status_sync(args, provider):
    """Handle the status subcommand synchronously."""
    backend = _create_backend(args, is_async=False)

    try:
        backend.connect()
        status_introspector = backend.introspector.status
        status_type = args.type

        if status_type == "all":
            _report_overview(status_introspector.get_overview(), args)
        elif status_type == "config":
            items = status_introspector.list_configuration(StatusCategory.CONFIGURATION)
            provider.display_results(
                [_serialize_for_output(item) for item in items],
                title="Configuration",
            )
        elif status_type == "performance":
            items = status_introspector.list_performance_metrics(StatusCategory.PERFORMANCE)
            provider.display_results(
                [_serialize_for_output(item) for item in items],
                title="Performance",
            )
        elif status_type == "storage":
            storage = status_introspector.get_storage_info()
            provider.display_results([_serialize_for_output(storage)], title="Storage")
        elif status_type == "databases":
            databases = status_introspector.list_databases()
            provider.display_results(
                [_serialize_for_output(database) for database in databases],
                title="Databases",
            )

    except ConnectionError as exc:
        print(f"Connection error: {exc}", file=sys.stderr)
        sys.exit(1)
    except QueryError as exc:
        print(f"Query error: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:  # the CLI reports the failure; it does not recover
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        if backend._client is not None:
            backend.disconnect()


async def _handle_status_async(args, provider):
    """Handle the status subcommand asynchronously."""
    backend = _create_backend(args, is_async=True)

    try:
        await backend.connect()
        status_introspector = backend.introspector.status
        status_type = args.type

        if status_type == "all":
            _report_overview(await status_introspector.get_overview(), args)
        elif status_type == "config":
            items = await status_introspector.list_configuration(StatusCategory.CONFIGURATION)
            provider.display_results(
                [_serialize_for_output(item) for item in items],
                title="Configuration",
            )
        elif status_type == "performance":
            items = await status_introspector.list_performance_metrics(StatusCategory.PERFORMANCE)
            provider.display_results(
                [_serialize_for_output(item) for item in items],
                title="Performance",
            )
        elif status_type == "storage":
            storage = await status_introspector.get_storage_info()
            provider.display_results([_serialize_for_output(storage)], title="Storage")
        elif status_type == "databases":
            databases = await status_introspector.list_databases()
            provider.display_results(
                [_serialize_for_output(database) for database in databases],
                title="Databases",
            )

    except ConnectionError as exc:
        print(f"Connection error: {exc}", file=sys.stderr)
        sys.exit(1)
    except QueryError as exc:
        print(f"Query error: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:  # the CLI reports the failure; it does not recover
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        if backend._client is not None:
            await backend.disconnect()


# ---------------------------------------------------------------------------
# Internal helper functions
# ---------------------------------------------------------------------------


def _model_dump(obj):
    """The pydantic-style dump an object declares, or ``None``.

    The attribute is spelled out rather than looked up from a string: an
    object either declares ``model_dump`` or it does not.
    """
    try:
        dump = obj.model_dump
    except AttributeError:
        return None
    return dump if callable(dump) else None


def _serialize_for_output(obj):
    """Serialize an object for JSON/CSV output."""
    if obj is None:
        return None
    dump = _model_dump(obj)
    if dump is not None:
        try:
            result = dump(mode="json")
            return _serialize_for_output(result)
        except TypeError:
            result = dump()
            return _serialize_for_output(result)
    if is_dataclass(obj) and not isinstance(obj, type):
        return {k: _serialize_for_output(v) for k, v in asdict(obj).items()}
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, dict):
        return {k: _serialize_for_output(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_serialize_for_output(item) for item in obj]
    if isinstance(obj, (str, int, float, bool)):
        return obj
    return str(obj)


def _report_overview(status, args) -> None:
    """Print the complete overview in the requested format.

    The nested overview is one document, so csv and tsv -- which describe a
    single flat table -- fall back to JSON. Without rich the same JSON is the
    only formatting that can carry the nesting, which is why the fallback is
    an outcome rather than an error.
    """
    effective_output = args.output
    if effective_output in ("csv", "tsv"):
        effective_output = "json"

    if effective_output == "json" or not RICH_AVAILABLE:
        print(json.dumps(_serialize_for_output(status.to_dict()), indent=2))
        return
    _display_status_rich(status, args.verbose)


def _format_size(size_bytes) -> str:
    """Format a byte count as a human-readable size."""
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(size_bytes)
    for unit in units:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def _format_value(value) -> str:
    """Format a status value the way the rich report shows it."""
    return "N/A" if value is None else str(value)


def _display_status_rich(status, verbose: int = 0):
    """Display the status overview using rich."""
    from rich.console import Console
    from rich.table import Table

    console = Console(force_terminal=True)

    console.print("\n[bold cyan]BigQuery Server Status[/bold cyan]\n")
    console.print(f"[bold]Version:[/bold] {status.server_version}")
    console.print(f"[bold]Vendor:[/bold] {status.server_vendor}")
    if status.server_name:
        console.print(f"[bold]Project:[/bold] {status.server_name}")

    if status.storage.total_size_bytes is not None:
        size_str = _format_size(status.storage.total_size_bytes)
        console.print(f"[bold]Logical Storage:[/bold] {size_str}")

    console.print()

    # Configuration section
    config_items = [
        item for item in status.configuration if item.category == StatusCategory.CONFIGURATION
    ]
    if config_items:
        console.print("[bold green]Configuration[/bold green]")
        config_table = Table(show_header=True, header_style="bold")
        config_table.add_column("Parameter")
        config_table.add_column("Value")
        if verbose >= 1:
            config_table.add_column("Description")
            config_table.add_column("Readonly")

        for item in config_items:
            row = [item.name, _format_value(item.value)]
            if verbose >= 1:
                row.extend([item.description or "", "Yes" if item.is_readonly else "No"])
            config_table.add_row(*row)

        console.print(config_table)
        console.print()

    # Performance section
    performance_items = [
        item for item in status.performance if item.category == StatusCategory.PERFORMANCE
    ]
    if performance_items:
        console.print("[bold green]Performance (last 24 hours)[/bold green]")
        performance_table = Table(show_header=True, header_style="bold")
        performance_table.add_column("Metric")
        performance_table.add_column("Value")
        if verbose >= 1:
            performance_table.add_column("Unit")

        for item in performance_items:
            row = [item.name, _format_value(item.value)]
            if verbose >= 1:
                row.append(item.unit or "")
            performance_table.add_row(*row)

        console.print(performance_table)
        console.print()

    # Storage section
    if status.storage.total_size_bytes is not None or status.storage.data_size_bytes is not None:
        console.print("[bold green]Storage[/bold green]")
        storage_table = Table(show_header=True, header_style="bold")
        storage_table.add_column("Metric")
        storage_table.add_column("Value")

        if status.storage.total_size_bytes is not None:
            storage_table.add_row(
                "Total Logical Size", _format_size(status.storage.total_size_bytes)
            )
        if status.storage.data_size_bytes is not None:
            storage_table.add_row(
                "Active Logical Size", _format_size(status.storage.data_size_bytes)
            )

        console.print(storage_table)
        console.print()
    elif status.storage.extra.get("reason"):
        console.print("[bold green]Storage[/bold green]")
        console.print(f"  [dim]Not read:[/dim] {status.storage.extra['reason']}")
        console.print()

    # Databases section
    if status.databases:
        console.print("[bold green]Databases[/bold green]")
        database_table = Table(show_header=True, header_style="bold")
        database_table.add_column("Dataset")
        database_table.add_column("Tables")
        if verbose >= 1:
            database_table.add_column("Location")
            database_table.add_column("Owner")

        for database in status.databases:
            row = [database.name, str(database.table_count or "N/A")]
            if verbose >= 1:
                row.extend(
                    [
                        database.extra.get("location") or "N/A",
                        database.owner or "N/A",
                    ]
                )
            database_table.add_row(*row)

        console.print(database_table)
        console.print()


__all__ = ["STATUS_TYPES", "create_parser", "handle"]
