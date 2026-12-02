# src/rhosocial/activerecord/backend/impl/bigquery/cli/named_connection.py
"""named-connection subcommand - Adapter for the shared CLI helper.

named-connection manages named connections rather than opening one, so it
needs no connection arguments and no ``-o`` (its output is a description).
The shared parser still takes a parent parser, so this passes an empty one.
"""

import argparse

from rhosocial.activerecord.backend.named_connection import NamedConnectionResolver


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

    provider = create_provider(
        getattr(args, "output", "table"),
        ascii_borders=getattr(args, "rich_ascii", False),
    )

    def named_connection_resolver_factory(name):
        return NamedConnectionResolver(name)

    handle_nc(args, named_connection_resolver_factory, provider)
