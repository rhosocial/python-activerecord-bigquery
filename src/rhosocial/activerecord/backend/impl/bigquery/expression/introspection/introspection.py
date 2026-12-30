# src/rhosocial/activerecord/backend/impl/bigquery/expression/introspection/introspection.py
"""BigQuery introspection statements, as expression nodes.

BigQuery answers metadata questions from its ``INFORMATION_SCHEMA`` views
rather than from a DB-API catalog, so the questions are ordinary ``SELECT``
statements over views the project owns. Each class below is one question: it
collects the parameters (which dataset, which project, which table) and
declares the dialect entry that formats it. The dialect mixin
(:class:`~...mixins.introspection.BigQueryIntrospectionMixin`) owns the
spelling -- the backtick quoting, the ``project.dataset`` qualifier, the
bind markers -- and assembles the statement from core expression nodes
(:class:`~rhosocial.activerecord.backend.expression.column_types.column.Column`,
:class:`~rhosocial.activerecord.backend.expression.predicates.InPredicate`,
:class:`~rhosocial.activerecord.backend.expression.predicates.LogicalPredicate`,
:class:`~rhosocial.activerecord.backend.expression.query_parts.OrderByClause`
...). Nothing in this module writes SQL text.

**Dataset and schema are the same level here.** BigQuery names relations
``project.dataset.table`` and has no schema under a dataset, so:

* ``schema`` carries the **dataset** (or a ``project.dataset`` pair, when the
  project is not the connection's default);
* ``catalog`` carries the **project** to qualify the dataset with, or
  ``None`` for "the connection's default project", which the docs spell as
  ``dataset.INFORMATION_SCHEMA.view``.

The documented spellings, all read 2026-10-24 (UTC):

* ``mydataset.INFORMATION_SCHEMA.TABLES`` -- dataset qualifier only
* ``myproject.mydataset.INFORMATION_SCHEMA.TABLES`` -- project and dataset
* ``myproject.\\`region-us\\`.INFORMATION_SCHEMA.TABLES`` -- region qualifier,
  which only ``SCHEMATA`` accepts
* ``\\`project_id\\`.dataset.INFORMATION_SCHEMA.view`` -- the escape form for a
  project ID that needs quoting, for example
  ``\\`bigquery-public-data\\`.census_bureau_usa.INFORMATION_SCHEMA.TABLES``

https://cloud.google.com/bigquery/docs/information-schema-intro
https://cloud.google.com/bigquery/docs/information-schema-tables

Which view answers which question:

======================  ==========================================
Question                View
======================  ==========================================
database info           ``@@project_id`` (documented system variable)
tables                  ``INFORMATION_SCHEMA.TABLES``
columns                 ``INFORMATION_SCHEMA.COLUMNS``
primary keys            ``INFORMATION_SCHEMA.TABLE_CONSTRAINTS``
                        joined to ``KEY_COLUMN_USAGE``
views                   ``INFORMATION_SCHEMA.VIEWS``
routines                ``INFORMATION_SCHEMA.ROUTINES``
datasets                ``INFORMATION_SCHEMA.SCHEMATA``
table options           ``INFORMATION_SCHEMA.TABLE_OPTIONS``
partitions              ``INFORMATION_SCHEMA.PARTITIONS``
======================  ==========================================

No BigQuery instance was available while writing this module. The statement
shapes follow the pages cited beside each class below.

**The ``COLUMNS`` projection is a parameter, and these two tables are its
values.** BigQuery's own ``COLUMNS`` view documents more columns than every
endpoint that speaks GoogleSQL answers, and a projection naming one an endpoint
lacks fails the *whole* question during analysis rather than answering it
``NULL``. So the question does not fix a projection in this module: the
statement carries the names it asks as a parameter, which is what lets the
introspector reask an endpoint with a shorter list once the first question has
failed. This module names the two values that parameter takes.
:data:`COLUMNS_PROJECTION_FULL` is the documented order, and it is the only
projection a real server is asked. ``_EMULATOR_COLUMNS_PROJECTION`` is the
column coverage of the ``goccy/bigquery-emulator`` this repository's CI runs
against -- a property of that emulator, not of BigQuery -- and it is reached
only after an endpoint has failed the documented list. The parameter
distinction the heading draws still holds: no question fixes a projection in
this module; the projection is the parameter the statement carries, and these
tables are the candidate values for it.
https://cloud.google.com/bigquery/docs/information-schema-columns
"""

from typing import TYPE_CHECKING, Optional, Sequence, Tuple

from rhosocial.activerecord.backend.expression.introspection import (
    ColumnDataProfileQueryStatement,
    IntrospectionExpression,
)

if TYPE_CHECKING:  # pragma: no cover
    from ...dialect import BigQueryDialect

#: Every column BigQuery's ``COLUMNS`` view documents, in documented order.
#: This is what a real server is asked, because it is what a real server
#: answers -- and it is the *only* way to read the families the emulator
#: projection leaves out: whether a column is generated, what a computed
#: column is computed from, what an identity column's bounds are, which
#: column the table clusters by.
#:
#: https://cloud.google.com/bigquery/docs/information-schema-columns
COLUMNS_PROJECTION_FULL: Tuple[str, ...] = (
    "table_catalog",
    "table_schema",
    "table_name",
    "column_name",
    "ordinal_position",
    "is_nullable",
    "data_type",
    "is_generated",
    "generation_expression",
    "is_stored",
    "is_hidden",
    "is_system_defined",
    "is_partitioning_column",
    "clustering_ordinal_position",
    "collation_name",
    "column_default",
    "rounding_mode",
    "is_identity",
    "identity_generation",
    "identity_start",
    "identity_increment",
    "identity_maximum",
    "identity_minimum",
    "identity_cycle",
)

#: The subset the ``goccy/bigquery-emulator`` this repository's CI runs
#: against answers -- 10 of the 24 documented columns. This is the emulator's
#: column coverage, not a fact about BigQuery, which is why the name says
#: "emulator" and why the table is private: no real server is asked for less
#: than the documented list. It is a *fallback*, chosen only after an endpoint
#: has failed the full projection (``...introspection.introspector`` reasks
#: with it once and remembers the choice), and the parser records which of the
#: two ran so that a name the endpoint was never asked is not read as an answer
#: of "no" (see ``COLUMNS_ASKED_KEY`` in ...introspection.introspector).
_EMULATOR_COLUMNS_PROJECTION: Tuple[str, ...] = (
    "table_catalog",
    "table_schema",
    "table_name",
    "column_name",
    "ordinal_position",
    "is_nullable",
    "data_type",
    "is_hidden",
    "is_system_defined",
    "is_partitioning_column",
)


__all__ = [
    "COLUMNS_PROJECTION_FULL",
    "BigQueryDatabaseInfoQueryStatement",
    "BigQueryTableListQueryStatement",
    "BigQueryColumnInfoQueryStatement",
    "BigQueryIndexInfoQueryStatement",
    "BigQueryViewListQueryStatement",
    "BigQueryViewInfoQueryStatement",
    "BigQueryRoutineListQueryStatement",
    "BigQueryDatasetListQueryStatement",
    "BigQueryTableOptionsQueryStatement",
    "BigQueryPartitionListQueryStatement",
    "BigQueryColumnDataProfileQueryStatement",
]


class BigQueryDatabaseInfoQueryStatement(IntrospectionExpression):
    """``SELECT @@project_id AS catalog_name``.

    The only database fact BigQuery answers over SQL is which project the
    query runs in: ``@@project_id`` is a documented read-only system
    variable, and there is no server version to read. The backend's own
    feature level is reported separately by the introspector, which parses
    the row.

    https://cloud.google.com/bigquery/docs/reference/system-variables
    """

    def __init__(self, dialect: "BigQueryDialect", schema: Optional[str] = None):
        """Initialize the statement.

        Args:
            dialect: The BigQuery dialect that formats this statement.
            schema: Unused -- the question is project-level. Present so the
                class matches the shape of the other introspection
                statements and a caller can pass one harmlessly.
        """
        super().__init__(dialect, schema)

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_database_info_query_statement"


class BigQueryTableListQueryStatement(IntrospectionExpression):
    """The ``INFORMATION_SCHEMA.TABLES`` question, parameterised.

    Args:
        dialect: The BigQuery dialect that formats this statement.
        schema: The dataset, or a ``project.dataset`` pair. Required: every
            ``TABLES`` query carries a dataset qualifier (the region
            qualifier is not accepted for this view).
        catalog: The project to qualify the dataset with, or ``None`` for
            the connection's default project.
        include_views: Whether views and materialized views are returned.
            Documented ``table_type`` spellings are ``BASE TABLE``,
            ``CLONE``, ``SNAPSHOT``, ``VIEW``, ``MATERIALIZED VIEW`` and
            ``EXTERNAL``.
        include_system: Ignored. BigQuery's ``TABLES`` view does not list
            system tables, so there is nothing for the flag to include; it
            is accepted so the core signature keeps working.
        table_type: One core ``TableType`` spelling (``BASE_TABLE``,
            ``VIEW``, ``MATERIALIZED_VIEW``, ``EXTERNAL`` ...), or one
            catalog spelling. The dialect expands the core spellings onto
            the catalog ones.

    https://cloud.google.com/bigquery/docs/information-schema-tables
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        schema: str,
        catalog: Optional[str] = None,
        include_views: bool = True,
        include_system: bool = False,
        table_type: Optional[str] = None,
    ):
        """Initialize the table list statement."""
        super().__init__(dialect, schema)
        self.catalog = catalog
        self.include_views = include_views
        self.include_system = include_system
        self.table_type = table_type

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_table_list_query_statement"


class BigQueryColumnInfoQueryStatement(IntrospectionExpression):
    """The ``INFORMATION_SCHEMA.COLUMNS`` question for one table.

    Pseudo columns (``_PARTITIONTIME``, ``_PARTITIONDATE``) are answered by
    the same view with ``is_hidden = 'YES'`` and a ``NULL``
    ``ordinal_position``. They are dropped by the parser rather than by a
    ``WHERE`` filter, because they are not part of the declared schema and
    the parser is where a row becomes an object.

    Args:
        dialect: The BigQuery dialect that formats this statement.
        table_name: The table whose columns are wanted.
        schema: The dataset, or a ``project.dataset`` pair. Required.
        catalog: The project to qualify the dataset with, or ``None``.
        projection: The catalog columns to select. Defaults to the whole
            documented list (:data:`COLUMNS_PROJECTION_FULL`), because that
            is what a real BigQuery answers; an endpoint that cannot answer
            a name fails the question during analysis, which is why the
            narrower ``_EMULATOR_COLUMNS_PROJECTION`` exists as a fallback
            rather than as the default.

    https://cloud.google.com/bigquery/docs/information-schema-columns
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        table_name: str,
        schema: str,
        catalog: Optional[str] = None,
        projection: Sequence[str] = COLUMNS_PROJECTION_FULL,
    ):
        """Initialize the column list statement."""
        super().__init__(dialect, schema)
        self.table_name = table_name
        self.catalog = catalog
        # Every parameter is collected at construction, and the projection is
        # one of them: the row a caller parses later says nothing about which
        # names were asked, so the statement is the only place that knows.
        self.projection: Tuple[str, ...] = tuple(projection)

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_column_info_query_statement"


class BigQueryIndexInfoQueryStatement(IntrospectionExpression):
    """The primary-key question, over ``TABLE_CONSTRAINTS``.

    BigQuery has no user-created indexes. ``TABLE_CONSTRAINTS`` documents
    ``constraint_type`` as either ``PRIMARY KEY`` or ``FOREIGN KEY``, so the
    primary-key rows are the ones that answer "what is the key of this
    table"; the join to ``KEY_COLUMN_USAGE`` supplies the constrained
    columns in order. Foreign keys exist but neither view names the
    referenced relation, so the foreign-key question refuses instead.

    Args:
        dialect: The BigQuery dialect that formats this statement.
        table_name: The table whose primary key is wanted.
        schema: The dataset, or a ``project.dataset`` pair. Required.
        catalog: The project to qualify the dataset with, or ``None``.

    https://cloud.google.com/bigquery/docs/information-schema-table-constraints
    https://cloud.google.com/bigquery/docs/information-schema-key-column-usage
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        table_name: str,
        schema: str,
        catalog: Optional[str] = None,
    ):
        """Initialize the index (primary key) statement."""
        super().__init__(dialect, schema)
        self.table_name = table_name
        self.catalog = catalog

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_index_info_query_statement"


class BigQueryViewListQueryStatement(IntrospectionExpression):
    """The ``INFORMATION_SCHEMA.VIEWS`` question.

    Args:
        dialect: The BigQuery dialect that formats this statement.
        schema: The dataset, or a ``project.dataset`` pair. Required.
        catalog: The project to qualify the dataset with, or ``None``.
        include_system: Ignored -- every row of this view is a user view.

    ``check_option`` is documented as always ``NULL`` for BigQuery; it is
    selected so the parsed object can say so rather than assume it.

    https://cloud.google.com/bigquery/docs/information-schema-views
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        schema: str,
        catalog: Optional[str] = None,
        include_system: bool = False,
    ):
        """Initialize the view list statement."""
        super().__init__(dialect, schema)
        self.catalog = catalog
        self.include_system = include_system

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_view_list_query_statement"


class BigQueryViewInfoQueryStatement(IntrospectionExpression):
    """One view's ``INFORMATION_SCHEMA.VIEWS`` question.

    Args:
        dialect: The BigQuery dialect that formats this statement.
        view_name: The view being asked about.
        schema: The dataset, or a ``project.dataset`` pair. Required.
        catalog: The project to qualify the dataset with, or ``None``.

    https://cloud.google.com/bigquery/docs/information-schema-views
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        view_name: str,
        schema: str,
        catalog: Optional[str] = None,
    ):
        """Initialize the single view statement."""
        super().__init__(dialect, schema)
        self.view_name = view_name
        self.catalog = catalog

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_view_info_query_statement"


class BigQueryRoutineListQueryStatement(IntrospectionExpression):
    """The ``INFORMATION_SCHEMA.ROUTINES`` question.

    BigQuery routines are the persistent user-defined functions, aggregate
    functions, table functions and stored procedures a dataset holds. The
    view is dataset-scoped, like ``VIEWS``, and the documented projection is
    asked for in the order the catalog documents.

    The ``routine_name`` slot is how one named routine is asked for: with a
    name the same question is filtered to that row, which is the ``get`` half
    of the family. Omitting it lists the dataset's routines.

    Args:
        dialect: The BigQuery dialect that formats this statement.
        schema: The dataset, or a ``project.dataset`` pair. Required.
        catalog: The project to qualify the dataset with, or ``None``.
        routine_name: The routine to narrow to, or ``None`` for the listing.

    https://cloud.google.com/bigquery/docs/information-schema-routines
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        schema: str,
        catalog: Optional[str] = None,
        routine_name: Optional[str] = None,
    ):
        """Initialize the routine list statement."""
        super().__init__(dialect, schema)
        self.catalog = catalog
        self.routine_name = routine_name

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_routine_list_query_statement"


class BigQueryDatasetListQueryStatement(IntrospectionExpression):
    """The ``INFORMATION_SCHEMA.SCHEMATA`` question (datasets).

    This is the one view that answers at project level rather than dataset
    level, and the only one that accepts a region qualifier. The documented
    scope table:

    * ``[PROJECT_ID.]INFORMATION_SCHEMA.SCHEMATA`` -- the US region;
    * ``[PROJECT_ID.]`region-REGION`.INFORMATION_SCHEMA.SCHEMATA`` -- one
      region, spelled ``region-us``, ``region-europe-north1``, ...

    Args:
        dialect: The BigQuery dialect that formats this statement.
        catalog: The project whose datasets are listed, or ``None`` for
            "the query-executing project".
        location: A dataset location (``US``, ``eu``, ``us-central1`` ...).
            The dialect prefixes ``region-`` when the value is not already
            a region qualifier; ``None`` reads the US multi-region, which
            is the documented default.

    https://cloud.google.com/bigquery/docs/information-schema-datasets-schemata
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        catalog: Optional[str] = None,
        location: Optional[str] = None,
    ):
        """Initialize the dataset list statement."""
        super().__init__(dialect, None)
        self.catalog = catalog
        self.location = location

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_dataset_list_query_statement"


class BigQueryTableOptionsQueryStatement(IntrospectionExpression):
    """The ``INFORMATION_SCHEMA.TABLE_OPTIONS`` question for one table.

    Options arrive as one row per option -- ``description``,
    ``expiration_timestamp``, ``labels``, ``partition_expiration_days``,
    ``require_partition_filter``, ``refresh_interval_minutes``, and the
    external-table ones -- so the same option name can appear more than
    once with a different ``option_type`` (``labels`` is an
    ``ARRAY<STRUCT<STRING, STRING>>``). They are kept as rows rather than
    folded into a dict for that reason.

    Args:
        dialect: The BigQuery dialect that formats this statement.
        table_name: The table whose options are wanted.
        schema: The dataset, or a ``project.dataset`` pair. Required.
        catalog: The project to qualify the dataset with, or ``None``.

    https://cloud.google.com/bigquery/docs/information-schema-table-options
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        table_name: str,
        schema: str,
        catalog: Optional[str] = None,
    ):
        """Initialize the table options statement."""
        super().__init__(dialect, schema)
        self.table_name = table_name
        self.catalog = catalog

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_table_options_query_statement"


class BigQueryPartitionListQueryStatement(IntrospectionExpression):
    """The ``INFORMATION_SCHEMA.PARTITIONS`` question for one table.

    ``partition_id`` is ``NULL`` for an unpartitioned table and
    ``__NULL__`` for the partition holding rows whose partitioning key is
    ``NULL``. Unlike ``SCHEMATA`` this view takes a dataset qualifier only,
    never a region qualifier.

    With *table_name* omitted the same question is asked of the whole
    dataset -- one row per partition of every table -- which is the reading
    a per-table total comes from: the reducer sums the rows it answers per
    table, so the dataset-scoped question stays one query rather than one
    per table.

    Args:
        dialect: The BigQuery dialect that formats this statement.
        table_name: The table whose partitions are wanted, or ``None`` for
            the dataset's partitions as a whole.
        schema: The dataset, or a ``project.dataset`` pair. Required.
        catalog: The project to qualify the dataset with, or ``None``.

    https://cloud.google.com/bigquery/docs/information-schema-partitions
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        table_name: Optional[str] = None,
        schema: Optional[str] = None,
        catalog: Optional[str] = None,
    ):
        """Initialize the partition list statement."""
        super().__init__(dialect, schema)
        self.table_name = table_name
        self.catalog = catalog

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_partition_list_query_statement"


class BigQueryColumnDataProfileQueryStatement(ColumnDataProfileQueryStatement):
    """Ask for one table's per-column profile, answered as a single row.

    Core's class already carries the question: the table, the dataset, and the
    column list an aggregating dialect cannot do without. This one adds the
    other fact the SQL needs, which is *which* of those columns the aggregates
    can read at all.

    BigQuery refuses ``MIN`` and ``MAX`` on ``ARRAY``, ``STRUCT``/``RECORD``,
    ``JSON``, ``GEOGRAPHY`` and ``RANGE`` columns -- they are not orderable -- and
    refuses ``COUNT(DISTINCT ...)`` on several of the same types, which are not
    groupable either. A statement that named such a column in those positions
    would not answer for the columns it can read: the server rejects the whole
    query. ``opaque_columns`` names them, and the formatter leaves their
    distinct count and both bounds as SQL ``NULL`` while still counting their
    nulls and the table's rows: "BigQuery cannot measure this about this type"
    rather than a fabricated zero.

    The introspector supplies that list from the column catalogue it reads the
    names from -- the only place the declared type is known without paying for
    the scan this statement is about to make.

    The profile is one row rather than one arm per column. A ``UNION ALL`` would
    be read as one table scan *per arm* and billed accordingly, which for a
    fifty-column table is fifty scans of the same bytes; one projection reads
    the table once. It also keeps each column's own bounds type, which a union
    cannot: BigQuery resolves one common type across a union's arms, and
    ``min_value`` carrying an ``INT64`` in one arm and a ``STRING`` in another
    is a type error rather than a coercion.

    ``format_method`` names the BigQuery entry rather than core's: §3 makes the
    entry the kind's own spelling, so this class declares
    ``format_bigquery_column_data_profile_query_statement`` and the dialect
    mixin answers it. Core's statement keeps its own entry, and the mixin's
    core-named answer reads ``opaque_columns`` when the statement carries it so
    that core's own statement -- which does not -- still formats, with every
    column assumed readable.
    """

    def __init__(
        self,
        dialect: "BigQueryDialect",
        table_name: str,
        schema: Optional[str] = None,
        columns: Sequence[str] = (),
        opaque_columns: Sequence[str] = (),
    ):
        """Initialize the column data profile statement.

        Args:
            dialect: The BigQuery dialect that formats this statement.
            table_name: The table whose columns are profiled.
            schema: The dataset, or a ``project.dataset`` pair. Required.
            columns: Every column of the table, in the order the profile's
                slots are projected.
            opaque_columns: The subset of *columns* whose declared type the
                aggregates cannot read. Their distinct count and bounds are
                formatted as ``NULL``.
        """
        super().__init__(
            dialect, table_name=table_name, schema=schema, columns=columns
        )
        self.opaque_columns = tuple(opaque_columns)

    @property
    def format_method(self) -> str:
        """The dialect formatting method that formats this expression."""
        return "format_bigquery_column_data_profile_query_statement"

    def __repr__(self) -> str:
        return (
            f"BigQueryColumnDataProfileQueryStatement("
            f"table_name={self.table_name!r}, schema={self.schema!r}, "
            f"columns={self.columns!r}, opaque_columns={self.opaque_columns!r})"
        )
