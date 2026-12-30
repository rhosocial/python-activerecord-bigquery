# src/rhosocial/activerecord/backend/impl/bigquery/cli/info.py
"""info subcommand -- BigQuery's adapter over the shared info command.

The shared command (``rhosocial.activerecord.backend.cli.info``) owns the
section vocabulary, the formatting, the JSON envelope and the exit codes. This
module supplies only what is BigQuery's own: the capability protocol families,
the vendor protocols and the ``--version`` flag. ``info`` is connection-free --
it describes a locally constructed dialect, never a server -- so the adapter
adds no connection flags and opens an unconnected backend.
"""

from rhosocial.activerecord.backend.cli import info as info_cli
from rhosocial.activerecord.backend.dialect.protocols import (
    AdvancedGroupingSupport,
    ArraySupport,
    ConstraintSupport,
    CreateSchemaSupport,
    CreateTableSupport,
    CTESupport,
    DataProfileIntrospectionSupport,
    DataTypeSupport,
    DdlExtractionIntrospectionSupport,
    DqlOrderSupport,
    ExplainSupport,
    FilterClauseSupport,
    IndexObjectSupport,
    JoinSupport,
    JSONSupport,
    LateralJoinSupport,
    MergeSupport,
    NamespaceSupport,
    OperationalStatsIntrospectionSupport,
    OrderedSetAggregationSupport,
    QualifyClauseSupport,
    ReturningSupport,
    SchemaNameSupport,
    SetOperationSupport,
    StructureIntrospectionSupport,
    TableObjectSupport,
    TimestampSupport,
    TransactionControlSupport,
    TruncateSupport,
    UpsertSupport,
    ViewObjectSupport,
    WindowFunctionSupport,
)
from rhosocial.activerecord.backend.impl.bigquery.protocols import (
    BigQueryArraySupport,
    BigQueryColumnQualificationSupport,
    BigQueryGeographySupport,
    BigQueryJSONSupport,
    BigQueryMaterializedViewSupport,
    BigQuerySchemaSupport,
    BigQueryStructSupport,
)

#: Core capability families BigQuery reports, in display order. The
#: BigQuery-only protocols are not here: they are the vendor family, which the
#: shared command appends as ``BigQuery-specific``.
#:
#: Introspection is four separate families in core -- structure, operational
#: statistics, data profiling and DDL extraction -- so each gets its own
#: group. One aggregate row would average a fully answered family with a
#: declined one and report a percentage that describes neither.
PROTOCOL_FAMILY_GROUPS = {
    "Query Features": [
        WindowFunctionSupport,
        CTESupport,
        FilterClauseSupport,
        SetOperationSupport,
        AdvancedGroupingSupport,
        QualifyClauseSupport,
        DqlOrderSupport,
    ],
    "JOIN Support": [JoinSupport, LateralJoinSupport],
    "Data Types": [JSONSupport, ArraySupport, DataTypeSupport, TimestampSupport],
    "DML Features": [
        ReturningSupport,
        UpsertSupport,
        MergeSupport,
        OrderedSetAggregationSupport,
    ],
    "Transaction Control": [TransactionControlSupport],
    "Query Analysis": [ExplainSupport],
    "Named objects": [
        TableObjectSupport,
        ViewObjectSupport,
        NamespaceSupport,
        SchemaNameSupport,
    ],
    "DDL": [
        CreateSchemaSupport,
        CreateTableSupport,
        IndexObjectSupport,
        ConstraintSupport,
        TruncateSupport,
    ],
    "Introspection: Structure": [StructureIntrospectionSupport],
    "Introspection: Operational stats": [OperationalStatsIntrospectionSupport],
    "Introspection: Data profile": [DataProfileIntrospectionSupport],
    "Introspection: DDL extraction": [DdlExtractionIntrospectionSupport],
}

#: BigQuery's own capability protocols, reported as the vendor family.
VENDOR_PROTOCOLS = [
    BigQueryStructSupport,
    BigQueryArraySupport,
    BigQueryJSONSupport,
    BigQueryGeographySupport,
    BigQuerySchemaSupport,
    BigQueryColumnQualificationSupport,
    BigQueryMaterializedViewSupport,
]


class BigQueryInfoCliAdapter:
    """BigQuery's answers to the shared info command's adapter questions."""

    def add_connection_args(self, parser):
        """Add nothing: ``info`` never connects to a server."""

    def open_backend(self, args):
        from rhosocial.activerecord.backend.impl.bigquery.backend.backend import (
            BigQueryBackend,
        )

        backend = BigQueryBackend()
        # No client is opened, so there is no server answer. The backend's
        # get_server_version() reports the configured feature level, which the
        # shared command would label "adapted from a live server".
        backend.get_server_version = lambda: None
        return backend

    def protocol_families(self):
        return PROTOCOL_FAMILY_GROUPS

    def vendor_protocols(self):
        return VENDOR_PROTOCOLS

    def version_arg(self, parser):
        parser.add_argument(
            "--version",
            default=None,
            help='BigQuery feature version to simulate (e.g., "3.0.0").',
        )


ADAPTER = BigQueryInfoCliAdapter()


def create_parser(subparsers):
    """Register the ``info`` subcommand."""
    return info_cli.register(subparsers, ADAPTER)


def handle(args):
    """Handle the ``info`` subcommand."""
    return info_cli.run(args, ADAPTER)


__all__ = ["ADAPTER", "PROTOCOL_FAMILY_GROUPS", "VENDOR_PROTOCOLS", "create_parser", "handle"]
