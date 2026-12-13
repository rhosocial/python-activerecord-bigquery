# src/rhosocial/activerecord/backend/impl/bigquery/cli/named_connection.py
"""named-connection subcommand - Adapter for the shared CLI helper.

named-connection manages named connections rather than opening one, so it
needs no connection arguments and no ``-o`` (its output is a description).
The shared parser still takes a parent parser, so this passes an empty one.
"""

import argparse
from dataclasses import dataclass

from rhosocial.activerecord.backend.named_connection import NamedConnectionResolver


@dataclass(frozen=True)
class _OutputOptions:
    """The output flags a shared parser may or may not declare.

    named-connection passes an empty parent parser, so ``output`` and
    ``rich_ascii`` are not guaranteed to be on the namespace. The adapter
    reads them once and hands the rest of the handler declared fields.
    """

    output: str = "table"
    rich_ascii: bool = False

    @classmethod
    def from_namespace(cls, args: argparse.Namespace) -> "_OutputOptions":
        namespace = vars(args)
        return cls(
            output=namespace.get("output", "table"),
            rich_ascii=namespace.get("rich_ascii", False),
        )


def create_parser(subparsers):
    """Create the named-connection subcommand parser."""
    from rhosocial.activerecord.backend.named_connection.cli import (
        create_named_connection_parser,
    )

    nc_epilog = """Examples:
  # List the connections in a module
  %(prog)s --list myapp.connections

  # Show one connection's details, without sensitive fields
  %(prog)s --show myapp.connections.prod

  # Resolve a connection config to JSON, with a parameter override
  %(prog)s --describe myapp.connections.prod --param dataset=staging
"""
    empty_parent = argparse.ArgumentParser(add_help=False)
    return create_named_connection_parser(subparsers, empty_parent, epilog=nc_epilog)


def handle(args):
    """Handle the named-connection subcommand."""
    from rhosocial.activerecord.backend.named_connection.cli import (
        handle_named_connection as handle_nc,
    )

    from .output import create_provider

    options = _OutputOptions.from_namespace(args)
    provider = create_provider(options.output, ascii_borders=options.rich_ascii)

    def named_connection_resolver_factory(name):
        return NamedConnectionResolver(name)

    handle_nc(args, named_connection_resolver_factory, provider)
