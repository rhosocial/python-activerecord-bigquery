# src/rhosocial/activerecord/backend/impl/bigquery/introspection/status_introspector.py
"""BigQuery server status introspection.

BigQuery is a serverless, fully managed service. There is no server process
whose variables, connection slots or session state can be queried over SQL,
so this module reports what *can* be observed -- the client-side connection
settings, the project's recent job history and its stored bytes -- and says
plainly when a family has no BigQuery equivalent rather than inventing one.

The five answers are:

``configuration``
    The ``BigQueryConnectionConfig`` fields this run was created from. They are
    client-side settings; BigQuery exposes no server variables.
``performance``
    Aggregates over the project's ``JOBS_BY_PROJECT`` rows for the last 24
    hours: job count, bytes processed and slot milliseconds.
``storage``
    Aggregates over ``TABLE_STORAGE``: total and active logical bytes. This
    view needs a configured location, because the documented region-qualified
    spelling is the only one this backend can address without guessing a
    project's region.
``databases``
    The project's datasets, from ``INFORMATION_SCHEMA.SCHEMATA`` via the
    introspector's existing ``list_datasets()``.
``users``
    Empty. A BigQuery user is an IAM identity, not an object in the project's
    catalog, so the directory has no row to report.

Configuration, performance and storage are the three families that can be
answered without inventing an object; connection and session information is
filled from the same client-side settings. Every item carries the reason in
``extra`` so a caller can tell "reported as absent" from "not applicable here".

SQL notes
---------
The two aggregate statements have no expression node in this backend yet,
so they are module constants below, each cited against its vendor page. They
are formatted with the same ``region-...`` qualifier the dialect's introspection
mixin produces. Neither statement was executed against a live project while
this module was written; the shape follows the documentation and the parsing
tests feed the documented column names directly.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from rhosocial.activerecord.backend.errors import DatabaseError
from rhosocial.activerecord.backend.introspection.status import (
    AbstractStatusIntrospector,
    AsyncAbstractStatusIntrospector,
    ConnectionInfo,
    DatabaseBriefInfo,
    ServerOverview,
    SessionInfo,
    StatusCategory,
    StatusItem,
    StorageInfo,
    UserInfo,
)

#: ``JOBS_BY_PROJECT`` aggregate over the last 24 hours.
#:
#: The documented region-qualified spelling is
#: ``region-REGION.INFORMATION_SCHEMA.JOBS_BY_PROJECT``; the view reports
#: jobs run in the query-executing project. A project with no configured
#: location is read from ``region-us`` and the caller records that default
#: in ``extra``.
#:
#: https://cloud.google.com/bigquery/docs/information-schema-jobs
_JOBS_BY_PROJECT_SQL = """\
SELECT
  COUNT(*) AS job_count,
  COALESCE(SUM(total_bytes_processed), 0) AS total_bytes_processed,
  COALESCE(SUM(total_slot_ms), 0) AS total_slot_ms
FROM {source}
WHERE creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 24 HOUR)
"""

#: ``TABLE_STORAGE`` aggregate over the project's tables.
#:
#: ``total_logical_bytes`` is the bytes the project is charged for at the
#: logical level, and ``active_logical_bytes`` is the share the active storage
#: tier holds. Both are summed across every table and partition the view
#: lists.
#:
#: https://cloud.google.com/bigquery/docs/information-schema-table-storage
_TABLE_STORAGE_SQL = """\
SELECT
  COALESCE(SUM(total_logical_bytes), 0) AS total_logical_bytes,
  COALESCE(SUM(active_logical_bytes), 0) AS active_logical_bytes
FROM {source}
"""

#: The row shape the two aggregate statements return, used to read tuple rows
#: from an executor that does not carry column names.
_JOBS_COLUMNS = ("job_count", "total_bytes_processed", "total_slot_ms")
_STORAGE_COLUMNS = ("total_logical_bytes", "active_logical_bytes")

#: Human labels for the client-side settings reported as configuration. The
#: value is the setting's purpose, not its current value.
_CONFIGURATION_DESCRIPTIONS = {
    "project": "The Google Cloud project this client reads and bills",
    "dataset": "The default dataset (BigQuery's schema level)",
    "location": "The dataset location used to qualify the regional INFORMATION_SCHEMA views",
    "api_endpoint": "The BigQuery API endpoint override (the emulator setting)",
}


class BigQueryStatusIntrospectorMixin:
    """Shared, I/O-free logic for the sync and async status introspectors.

    Everything here is a pure function of the backend's configuration or of
    the rows one of the concrete classes executed: SQL text is created once,
    rows are parsed once, and the two directions cannot report different
    shapes for one project.
    """

    def _get_vendor_name(self) -> str:
        """Return the vendor name used in overviews and reports."""
        return "BigQuery"

    # ------------------------------------------------------------------ #
    # Configuration and connection state
    # ------------------------------------------------------------------ #

    def _config(self) -> Any:
        """The connection config this backend was created from."""
        return self._backend.config

    def _setting(self, name: str) -> Any:
        """Read one declared connection setting, or ``None`` when unknown.

        The names are the fields :class:`BigQueryConnectionConfig` (and its
        connection mixins) declare; an undeclared name is not a setting and
        answers ``None`` rather than being resolved from a string.
        """
        config = self._config()
        if config is None:
            return None
        settings = {
            "project": config.project,
            "dataset": config.dataset,
            "location": config.location,
            "api_endpoint": config.api_endpoint,
            "user": config.user,
        }
        return settings.get(name)

    def _configuration_items(self) -> List[StatusItem]:
        """The client-side settings, as ``CONFIGURATION`` status items.

        BigQuery does not expose server variables over SQL, so the only
        configuration values this process can honestly report are the ones
        it supplied to the client. Each item says so in its description and
        in ``extra``, which keeps a reader from mistaking this list for a
        server's ``SHOW VARIABLES`` equivalent.
        """
        items: List[StatusItem] = []
        for name in ("project", "dataset", "location", "api_endpoint"):
            purpose = _CONFIGURATION_DESCRIPTIONS[name]
            items.append(
                StatusItem(
                    name=name,
                    value=self._setting(name),
                    category=StatusCategory.CONFIGURATION,
                    description=(
                        f"{purpose}. Client-side setting; BigQuery exposes no " "server variables."
                    ),
                    is_readonly=True,
                    is_dynamic=False,
                    extra={
                        "source": "BigQueryConnectionConfig",
                        "server_variable": False,
                    },
                )
            )
        return items

    def _connection_info(self) -> ConnectionInfo:
        """Return an empty ``ConnectionInfo`` with the reason recorded.

        BigQuery accepts requests through its API rather than by holding a
        slot on a database server, so there is no session limit, active
        count or idle count to report.
        """
        return ConnectionInfo(
            extra={
                "note": (
                    "BigQuery is a serverless service: it exposes no session or "
                    "connection limit. The value is not zero; the concept does "
                    "not apply."
                ),
                "serverless": True,
            }
        )

    def _session_info(self) -> SessionInfo:
        """Describe this client's connection from its configuration.

        The user is left ``None`` because BigQuery's authenticated identity is
        an IAM principal, not a catalog user the backend can name without an
        extra identity lookup. The project and dataset are the two namespace
        levels a session works in.
        """
        return SessionInfo(
            user=self._setting("user"),
            database=self._setting("project"),
            schema=self._setting("dataset"),
            extra={
                "location": self._setting("location"),
                "api_endpoint": self._setting("api_endpoint"),
                "authentication": "IAM / Application Default Credentials",
                "note": "A BigQuery user is an IAM identity, not a catalog object.",
            },
        )

    # ------------------------------------------------------------------ #
    # Region qualifiers and SQL
    # ------------------------------------------------------------------ #

    def _region_qualifier(self, location: Optional[str]) -> Optional[str]:
        """Return the ``region-REGION`` qualifier for a configured location.

        This delegates to the dialect's introspection mixin, which already
        owns the spelling the other regional views use, so status and
        ``SCHEMATA`` cannot disagree about what ``US`` becomes.
        """
        return self.dialect._region_qualifier(location)

    def _jobs_region(self) -> Tuple[str, bool]:
        """The qualifier for the jobs view and whether it was defaulted.

        A configured location wins. Without one the documented default
        (``region-us``) is read and the caller marks the default in ``extra``;
        unlike ``TABLE_STORAGE``, the jobs view does have a documented
        multi-region default, so reading it is honest rather than a guess.
        """
        qualifier = self._region_qualifier(self._setting("location"))
        if qualifier:
            return qualifier, False
        return "region-us", True

    def _storage_region(self) -> Optional[str]:
        """The qualifier for ``TABLE_STORAGE``, or ``None`` when unknowable.

        This backend only addresses the region-qualified spelling, and a
        project's region cannot be inferred from its ID. Without a configured
        location the honest answer is an empty ``StorageInfo`` with the
        reason, not a US read that would silently miss a non-US project.
        """
        return self._region_qualifier(self._setting("location"))

    def _information_schema_source(self, region: str, view: str) -> str:
        """Quote ``region-REGION`` and append ``.INFORMATION_SCHEMA.<view>``."""
        return f"{self.dialect.format_identifier(region)}.INFORMATION_SCHEMA.{view}"

    def _jobs_sql(self) -> Tuple[str, Tuple]:
        """Format the 24-hour jobs aggregate."""
        region, _defaulted = self._jobs_region()
        source = self._information_schema_source(region, "JOBS_BY_PROJECT")
        return _JOBS_BY_PROJECT_SQL.format(source=source), ()

    def _table_storage_sql(self) -> Optional[Tuple[str, Tuple]]:
        """Format the storage aggregate, or ``None`` without a location."""
        region = self._storage_region()
        if region is None:
            return None
        source = self._information_schema_source(region, "TABLE_STORAGE")
        return _TABLE_STORAGE_SQL.format(source=source), ()

    # ------------------------------------------------------------------ #
    # Row parsing
    # ------------------------------------------------------------------ #

    @staticmethod
    def _row_value(
        row: Any,
        key: str,
        columns: Optional[Sequence[str]] = None,
    ) -> Any:
        """Read one value from a dict, a named tuple or a plain sequence.

        BigQuery's client returns column-name → value dicts, which is the
        normal path. A test fixture or a future executor may hand back a
        tuple instead; *columns* is then the documented projection order.
        Keys are compared case-insensitively for the same reason the
        introspector's own ``_row_get`` does: the catalog's spelling does not
        change what the value means.
        """
        if row is None:
            return None
        try:
            row = row._asdict()
        except AttributeError:
            pass
        if isinstance(row, Mapping):
            lowered = {str(column).lower(): value for column, value in row.items()}
            return lowered.get(key.lower())
        if columns is not None and isinstance(row, (tuple, list)):
            lowered_columns = tuple(column.lower() for column in columns)
            if key.lower() in lowered_columns:
                return row[lowered_columns.index(key.lower())]
        return None

    @staticmethod
    def _as_int(value: Any) -> Optional[int]:
        """Read a count or byte total as an ``int``, or ``None``."""
        if value is None or isinstance(value, bool):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _isoformat(value: Any) -> Optional[str]:
        """Format a catalog time as ISO-8601 text, leaving absent values absent."""
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.isoformat()
        return str(value)

    # ------------------------------------------------------------------ #
    # Feature answers
    # ------------------------------------------------------------------ #

    def _performance_items(self, rows: List[Any]) -> List[StatusItem]:
        """Parse the jobs aggregate into three ``PERFORMANCE`` items.

        The SQL coalesces both sums to zero, so a project with no jobs in the
        window answers ``0`` rather than ``NULL``. A row that is missing
        altogether is not a measured zero: the item values stay ``None`` so
        the report says "not read", not "nothing happened".
        """
        region, defaulted = self._jobs_region()
        row = rows[0] if rows else None
        common_extra: Dict[str, Any] = {
            "source": "INFORMATION_SCHEMA.JOBS_BY_PROJECT",
            "window": "last 24 hours",
            "region": region,
            "region_defaulted": defaulted,
        }
        return [
            StatusItem(
                name="job_count",
                value=self._as_int(self._row_value(row, "job_count", _JOBS_COLUMNS)),
                category=StatusCategory.PERFORMANCE,
                description="Jobs run in the project during the last 24 hours",
                unit="jobs",
                is_readonly=True,
                is_dynamic=False,
                extra=dict(common_extra),
            ),
            StatusItem(
                name="total_bytes_processed",
                value=self._as_int(self._row_value(row, "total_bytes_processed", _JOBS_COLUMNS)),
                category=StatusCategory.PERFORMANCE,
                description="Bytes processed by those jobs",
                unit="bytes",
                is_readonly=True,
                is_dynamic=False,
                extra=dict(common_extra),
            ),
            StatusItem(
                name="total_slot_ms",
                value=self._as_int(self._row_value(row, "total_slot_ms", _JOBS_COLUMNS)),
                category=StatusCategory.PERFORMANCE,
                description="Slot milliseconds consumed by those jobs",
                unit="milliseconds",
                is_readonly=True,
                is_dynamic=False,
                extra=dict(common_extra),
            ),
        ]

    def _storage_from_rows(self, rows: List[Any], region: str) -> StorageInfo:
        """Parse the storage aggregate into the core ``StorageInfo`` slots.

        ``total_size_bytes`` receives the logical total and
        ``data_size_bytes`` the active share. Logical bytes are what the
        project is billed for and what the catalog reports, so both the raw
        words and the region are kept in ``extra`` for a caller that needs to
        distinguish them from physical bytes.
        """
        row = rows[0] if rows else None
        total = self._as_int(self._row_value(row, "total_logical_bytes", _STORAGE_COLUMNS))
        active = self._as_int(self._row_value(row, "active_logical_bytes", _STORAGE_COLUMNS))
        storage = StorageInfo(
            total_size_bytes=total,
            data_size_bytes=active,
            extra={
                "source": "INFORMATION_SCHEMA.TABLE_STORAGE",
                "region": region,
                "total_logical_bytes": total,
                "active_logical_bytes": active,
                "logical": True,
            },
        )
        if not rows:
            storage.extra["reason"] = "the TABLE_STORAGE query returned no row"
        elif total is None and active is None:
            storage.extra["reason"] = "the TABLE_STORAGE query returned no usable totals"
        return storage

    def _storage_unavailable(self, reason: str) -> StorageInfo:
        """Return an empty ``StorageInfo`` that says why it is empty."""
        return StorageInfo(
            extra={
                "source": "INFORMATION_SCHEMA.TABLE_STORAGE",
                "reason": reason,
            }
        )

    def _database_briefs(self, datasets: List[Any]) -> List[DatabaseBriefInfo]:
        """Map ``BigQueryDatasetInfo`` rows onto core's database shape.

        A dataset is the namespace a table lives in, so it takes the
        ``name`` slot. The catalog's owner, location and timestamps have no
        typed slot in the common minimum and are preserved in ``extra``;
        times are formatted ISO-8601 so the result stays JSON-serialisable.
        """
        return [
            DatabaseBriefInfo(
                name=dataset.schema_name,
                owner=dataset.schema_owner,
                extra={
                    "catalog_name": dataset.catalog_name,
                    "location": dataset.location,
                    "creation_time": self._isoformat(dataset.creation_time),
                    "last_modified_time": self._isoformat(dataset.last_modified_time),
                    "ddl": dataset.ddl,
                    "default_collation_name": dataset.default_collation_name,
                    "sync_status": dataset.sync_status,
                },
            )
            for dataset in datasets
        ]

    # ------------------------------------------------------------------ #
    # Overview
    # ------------------------------------------------------------------ #

    def _server_version(self) -> str:
        """Return the backend's feature level as the reported version string.

        BigQuery reports no server release over SQL, and this backend's
        ``get_server_version()`` returns its configured feature-level tuple.
        Joining it here keeps the report a string without pretending it is a
        vendor release number.
        """
        try:
            version = self._backend.get_server_version()
        except (AttributeError, TypeError):
            version = self._backend._version
        if isinstance(version, (tuple, list)):
            return ".".join(str(part) for part in version)
        if version is None:
            return ""
        return str(version)

    def _overview_extra(self) -> Dict[str, Any]:
        """The overview-level notes shared by both directions."""
        return {
            "version_source": (
                "backend feature level; BigQuery reports no server release over SQL"
            ),
            "serverless": True,
            "project": self._setting("project"),
            "dataset": self._setting("dataset"),
            "location": self._setting("location"),
            "note": (
                "BigQuery exposes no server variables, connection slots or session "
                "state; configuration items are client-side settings."
            ),
        }

    def _create_overview(
        self,
        configuration: List[StatusItem],
        performance: List[StatusItem],
        storage: StorageInfo,
        databases: List[DatabaseBriefInfo],
        session: SessionInfo,
        connections: ConnectionInfo,
    ) -> ServerOverview:
        """Assemble the five answers into one ``ServerOverview``."""
        return ServerOverview(
            server_version=self._server_version(),
            server_vendor=self._get_vendor_name(),
            server_name=self._setting("project") or "BigQuery",
            session=session,
            configuration=configuration,
            performance=performance,
            connections=connections,
            storage=storage,
            databases=databases,
            users=[],
            extra=self._overview_extra(),
        )


class BigQueryStatusIntrospector(BigQueryStatusIntrospectorMixin, AbstractStatusIntrospector):
    """Synchronous BigQuery status introspector.

    Access it through ``backend.introspector.status``::

        status = BigQueryBackend(connection_config=config)
        status.connect()
        overview = status.introspector.status.get_overview()
        print(overview.configuration)
    """

    def __init__(self, backend: Any, executor: Any = None) -> None:
        """Initialize the status introspector.

        Args:
            backend: The BigQuery backend whose configuration is reported.
            executor: The sync executor used for the regional aggregates.
                Defaults to the main introspector's, which is already wired to
                ``backend.execute()`` rather than a DB-API cursor.
        """
        super().__init__(backend)
        if executor is None:
            executor = backend.introspector._executor
        self._executor = executor

    def get_overview(self) -> ServerOverview:
        """Return the complete BigQuery status overview."""
        return self._create_overview(
            configuration=self.list_configuration(),
            performance=self.list_performance_metrics(),
            storage=self.get_storage_info(),
            databases=self.list_databases(),
            session=self.get_session_info(),
            connections=self.get_connection_info(),
        )

    def list_configuration(self, category: Optional[StatusCategory] = None) -> List[StatusItem]:
        """List the client-side connection settings.

        Every item is a ``CONFIGURATION`` item, so any other category is an
        empty list rather than a filtered view of this one.
        """
        if category is not None and category != StatusCategory.CONFIGURATION:
            return []
        return self._configuration_items()

    def list_performance_metrics(
        self, category: Optional[StatusCategory] = None
    ) -> List[StatusItem]:
        """List the last 24 hours' job aggregates.

        A failed read (usually a missing ``bigquery.jobs.listAll`` permission)
        answers an empty list rather than an error, so ``status all`` still
        reports the families it can answer. The values are then ``None`` in
        the overview, which says "not read" rather than "zero". The statement
        follows the vendor page; it has not been run against a live project.
        """
        if category is not None and category != StatusCategory.PERFORMANCE:
            return []
        sql, params = self._jobs_sql()
        try:
            rows = self._executor.execute(sql, params)
        except DatabaseError:
            return []
        return self._performance_items(rows)

    def get_connection_info(self) -> ConnectionInfo:
        """Return an empty ``ConnectionInfo`` with the serverless note."""
        return self._connection_info()

    def get_storage_info(self) -> StorageInfo:
        """Read the project's logical storage totals.

        Without a configured location, or when the aggregate cannot be read,
        this answers the empty ``StorageInfo`` with the reason in ``extra``.
        The statement follows the vendor page; it has not been run against a
        live project.
        """
        statement = self._table_storage_sql()
        if statement is None:
            return self._storage_unavailable(
                "no location configured: TABLE_STORAGE is only addressable at "
                "region scope, and this project's region cannot be inferred"
            )
        sql, params = statement
        try:
            rows = self._executor.execute(sql, params)
        except DatabaseError as exc:
            return self._storage_unavailable(f"TABLE_STORAGE could not be read: {exc}")
        return self._storage_from_rows(rows, self._storage_region())

    def list_databases(self) -> List[DatabaseBriefInfo]:
        """List the project's datasets as brief database entries."""
        return self._database_briefs(self._backend.introspector.list_datasets())

    def list_users(self) -> List[UserInfo]:
        """Return an empty list: BigQuery users are IAM identities.

        A BigQuery user is not a catalog object and ``INFORMATION_SCHEMA``
        has no view that lists project principals. Answering an empty list is
        the honest directory result; it does not claim the project has no
        users, only that this catalog has no user rows.
        """
        return []

    def get_session_info(self) -> SessionInfo:
        """Describe this client's project, dataset and location."""
        return self._session_info()


class AsyncBigQueryStatusIntrospector(
    BigQueryStatusIntrospectorMixin, AsyncAbstractStatusIntrospector
):
    """Asynchronous BigQuery status introspector.

    The async twin of :class:`BigQueryStatusIntrospector`. Every I/O method
    awaits the same question and shares the same parsing helpers, so the two
    directions cannot disagree about a project's report.
    """

    def __init__(self, backend: Any, executor: Any = None) -> None:
        """Initialize the async status introspector.

        Args:
            backend: The BigQuery backend whose configuration is reported.
            executor: The async executor used for the regional aggregates.
                Defaults to the main introspector's.
        """
        super().__init__(backend)
        if executor is None:
            executor = backend.introspector._executor
        self._executor = executor

    async def get_overview(self) -> ServerOverview:
        """Return the complete BigQuery status overview."""
        return self._create_overview(
            configuration=await self.list_configuration(),
            performance=await self.list_performance_metrics(),
            storage=await self.get_storage_info(),
            databases=await self.list_databases(),
            session=await self.get_session_info(),
            connections=await self.get_connection_info(),
        )

    async def list_configuration(
        self, category: Optional[StatusCategory] = None
    ) -> List[StatusItem]:
        """List the client-side connection settings."""
        if category is not None and category != StatusCategory.CONFIGURATION:
            return []
        return self._configuration_items()

    async def list_performance_metrics(
        self, category: Optional[StatusCategory] = None
    ) -> List[StatusItem]:
        """List the last 24 hours' job aggregates."""
        if category is not None and category != StatusCategory.PERFORMANCE:
            return []
        sql, params = self._jobs_sql()
        try:
            rows = await self._executor.execute(sql, params)
        except DatabaseError:
            return []
        return self._performance_items(rows)

    async def get_connection_info(self) -> ConnectionInfo:
        """Return an empty ``ConnectionInfo`` with the serverless note."""
        return self._connection_info()

    async def get_storage_info(self) -> StorageInfo:
        """Read the project's logical storage totals."""
        statement = self._table_storage_sql()
        if statement is None:
            return self._storage_unavailable(
                "no location configured: TABLE_STORAGE is only addressable at "
                "region scope, and this project's region cannot be inferred"
            )
        sql, params = statement
        try:
            rows = await self._executor.execute(sql, params)
        except DatabaseError as exc:
            return self._storage_unavailable(f"TABLE_STORAGE could not be read: {exc}")
        return self._storage_from_rows(rows, self._storage_region())

    async def list_databases(self) -> List[DatabaseBriefInfo]:
        """List the project's datasets as brief database entries."""
        return self._database_briefs(await self._backend.introspector.list_datasets())

    async def list_users(self) -> List[UserInfo]:
        """Return an empty list: BigQuery users are IAM identities."""
        return []

    async def get_session_info(self) -> SessionInfo:
        """Describe this client's project, dataset and location."""
        return self._session_info()


__all__ = [
    "BigQueryStatusIntrospectorMixin",
    "BigQueryStatusIntrospector",
    "AsyncBigQueryStatusIntrospector",
]
