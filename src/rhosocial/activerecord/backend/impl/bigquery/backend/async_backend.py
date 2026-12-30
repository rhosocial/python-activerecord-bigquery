# src/rhosocial/activerecord/backend/impl/bigquery/backend/async_backend.py
"""BigQuery asynchronous backend implementation."""
import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from rhosocial.activerecord.backend.base import AsyncStorageBackend, ensure_reconnect_allowed
from rhosocial.activerecord.backend.base.execution_logging import (
    log_execution_error, log_execution_start,
)
from rhosocial.activerecord.backend.errors import DatabaseError
from rhosocial.activerecord.backend.options import ExecutionOptions, LogContext
from rhosocial.activerecord.backend.result import QueryResult
from rhosocial.activerecord.backend.schema import StatementType
from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError
from rhosocial.activerecord.backend.introspection.backend_mixin import (
    IntrospectorBackendMixin,
)
from rhosocial.activerecord.backend.type_adapter import SQLTypeAdapter

from ..config import BigQueryConnectionConfig
from ..dialect import BigQueryDialect
from ..suggestion import (
    BigQueryDataAdapterSuggestionMixin,
    BigQuerySpecificDataAdapterSuggestionMixin,
)
from ..async_transaction import AsyncBigQueryTransactionManager
from .backend import (
    _classify_bigquery_error, _default_dataset_reference,
    _translate_bigquery_error, _translate_connect_error,
    _translate_job_errors, log_result_summary,
)
from .qualified_names import BigQueryQualifiedNameMixin


class AsyncBigQueryBackend(
    IntrospectorBackendMixin,
    BigQueryQualifiedNameMixin,
    BigQueryDataAdapterSuggestionMixin,
    BigQuerySpecificDataAdapterSuggestionMixin,
    AsyncStorageBackend,
):
    """BigQuery native async backend.

    ``backend.introspector`` answers metadata questions from BigQuery's
    ``INFORMATION_SCHEMA`` views; see
    :class:`~...introspection.AsyncBigQueryIntrospector`.
    """

    def __init__(self, **kwargs):
        version = kwargs.pop('version', None) or (3, 0, 0)
        if 'connection_config' not in kwargs or kwargs.get('connection_config') is None:
            config_params = {
                'project': kwargs.get('project'),
                'dataset': kwargs.get('dataset'),
                'location': kwargs.get('location'),
                'credentials_path': kwargs.get('credentials_path'),
                'credentials_json': kwargs.get('credentials_json'),
                'api_endpoint': kwargs.get('api_endpoint'),
                'use_anonymous_credentials': kwargs.get('use_anonymous_credentials') or False,
            }
            config_params = {k: v for k, v in config_params.items() if v is not None}
            kwargs['connection_config'] = BigQueryConnectionConfig(**config_params)
        super().__init__(**kwargs)
        self._version = version
        # Declared up front: connection state is read without reflection.
        self._client = None
        self._connected = False
        # Serialises connect/disconnect/reconnect/ping across tasks. Created
        # lazily: on Python 3.9 an asyncio.Lock() binds to the thread's current
        # event loop, and a backend may be constructed before one exists.
        self._connection_lock: Optional[asyncio.Lock] = None
        # Monotonic per-column client-side PK counters (see insert()).
        self._pk_counters = {}
        # Keep the async backend's adapter registry in step with the sync one.
        from .backend import BigQueryBackend
        BigQueryBackend._register_bigquery_adapters(self)

    def get_type_adapters(self) -> List["SQLTypeAdapter"]:
        """Return the adapter instances this backend provides.

        The async backend keeps its adapter registry in step with the sync one,
        so the inventory is the same; see
        :meth:`BigQueryBackend.get_type_adapters`.
        """
        from .backend import BigQueryBackend
        return BigQueryBackend.get_type_adapters(self)

    def _lock(self) -> asyncio.Lock:
        """The connection lock, created inside the running loop."""
        if self._connection_lock is None:
            self._connection_lock = asyncio.Lock()
        return self._connection_lock

    async def connect(self) -> None:
        async with self._lock():
            await self._connect_locked()

    async def _connect_locked(self) -> None:
        """Create the client; the caller holds ``_connection_lock``."""
        if self._client is not None:
            self._connected = True
            return
        try:
            from google.cloud import bigquery
            from google.auth.credentials import AnonymousCredentials
            from google.api_core.client_options import ClientOptions
            config = self.config
            endpoint = config.api_endpoint or None
            use_anonymous = config.use_anonymous_credentials
            client_options = ClientOptions(api_endpoint=endpoint) if endpoint else None
            default_dataset = _default_dataset_reference(config)
            # See BigQueryBackend.connect: the dataset is bound through the
            # default query job configuration, not a ``Client`` argument.
            default_job_config = (
                bigquery.QueryJobConfig(default_dataset=default_dataset)
                if default_dataset
                else None
            )
            if use_anonymous:
                self._client = bigquery.Client(
                    project=config.project or 'test',
                    credentials=AnonymousCredentials(),
                    client_options=client_options,
                    default_query_job_config=default_job_config,
                )
            elif config.credentials_path:
                self._client = bigquery.Client.from_service_account_json(
                    config.credentials_path,
                    client_options=client_options,
                    default_query_job_config=default_job_config,
                )
            elif config.credentials_json:
                self._client = bigquery.Client.from_service_account_info(
                    config.credentials_json,
                    client_options=client_options,
                    default_query_job_config=default_job_config,
                )
            else:
                project = config.project
                self._client = bigquery.Client(
                    project=project,
                    client_options=client_options,
                    default_query_job_config=default_job_config,
                )
            self._connected = True
            self.log(logging.DEBUG, "Connected to BigQuery")
        except Exception as e:
            # The connection phase always surfaces ``ConnectionError``; the
            # translator only decides whether the failure is transient.
            raise _translate_connect_error(e) from e

    async def disconnect(self) -> None:
        async with self._lock():
            await self._disconnect_locked()

    async def _disconnect_locked(self) -> None:
        """Drop the client; the caller holds ``_connection_lock``.

        An active transaction is rolled back first. The client and the
        transaction manager are cleared in ``finally`` even when that rollback
        fails: keeping a dead client installed would let the next statement
        run outside the caller's transaction.
        """
        client = self._client
        manager = self._transaction_manager
        if client is None:
            self._client = None
            self._connection = None
            self._cursor = None
            self._transaction_manager = None
            self._connected = False
            self.log(logging.DEBUG, "Disconnect called on already closed connection")
            return

        self.log(logging.INFO, "Disconnecting from BigQuery")
        try:
            if manager is not None and manager.is_active:
                self.log(logging.WARNING, "Active transaction detected during disconnect, rolling back")
                try:
                    await manager.rollback()
                except Exception as exc:  # noqa: BLE001 - the cleanup must still run
                    self.log(
                        logging.WARNING,
                        f"Rollback during disconnect failed; the transaction outcome is "
                        f"unknown and the manager is discarded: {exc}",
                    )
            # BigQuery client doesn't require explicit close
        finally:
            self._client = None
            self._connection = None
            self._cursor = None
            self._transaction_manager = None
            self._connected = False

    async def ping(self, reconnect: bool = True) -> bool:
        """Check that the client can still reach the service.

        Raises:
            ConnectionLostError: If a reconnect is needed while a transaction
                is active. The transaction owns the session; replacing the
                client would split the caller's work across two sessions.
        """
        if self._client is None:
            if not reconnect:
                return False
            ensure_reconnect_allowed(self, "ping")
            try:
                await self.connect()
                return True
            except ConnectionError as e:
                self.log(logging.WARNING, f"Reconnection failed during ping: {e}")
                return False
        try:
            dataset_ref = self._client.dataset(self.config.dataset or 'default')
            list(self._client.list_dataset_refs(dataset_ref))
            return True
        except Exception as e:
            self.log(logging.WARNING, f"BigQuery connection ping failed: {e}")
            if not reconnect:
                return False
            # Raises ConnectionLostError instead of returning False when a
            # transaction owns the connection.
            if await self._reconnect():
                return True
            self.log(logging.WARNING, "Failed to reconnect")
            return False

    async def _reconnect(self) -> bool:
        """Attempt to reconnect to BigQuery.

        Raises:
            ConnectionLostError: If a transaction owns the connection.
        """
        stale = self._client
        async with self._lock():
            # Another task may have replaced the client while this one waited
            # for the lock; reconnecting again would kill a healthy one.
            if self._client is not None and self._client is not stale:
                return True
            ensure_reconnect_allowed(self, "reconnect")
            try:
                self.log(logging.INFO, "Attempting to reconnect...")
                await self._disconnect_locked()
                await self._connect_locked()
                self.log(logging.INFO, "Reconnection successful")
                return True
            except Exception as exc:
                self.log(logging.WARNING, f"Reconnection failed: {exc}")
                return False

    @property
    def transaction_manager(self) -> AsyncBigQueryTransactionManager:
        """The backend's one transaction manager (see the sync counterpart)."""
        if self._transaction_manager is None:
            self._transaction_manager = AsyncBigQueryTransactionManager(self)
        return self._transaction_manager

    @property
    def dialect(self) -> BigQueryDialect:
        # See BigQueryBackend.dialect: the configured dataset qualifies names
        # a caller leaves unqualified.
        return BigQueryDialect(
            version=self._version,
            default_dataset=self.config.dataset,
        )

    def _create_introspector(self) -> Any:
        """Return the BigQuery introspector with its own executor (async).

        The executor is BigQuery's: the core one awaits a DB-API cursor,
        which this backend does not have -- statements run through
        ``backend.execute()`` and come back already dict-shaped.
        """
        from ..introspection import (
            AsyncBigQueryIntrospector,
            AsyncBigQueryIntrospectorExecutor,
        )

        return AsyncBigQueryIntrospector(
            self, AsyncBigQueryIntrospectorExecutor(self)
        )

    async def execute(
        self,
        sql: str,
        params: Optional[Tuple] = None,
        returning: Optional[Any] = None,
        column_adapters: Optional[Dict] = None,
        *,
        options: Optional[Any] = None,
    ) -> QueryResult:
        """
        Execute a SQL statement against BigQuery asynchronously.

        Mirrors :meth:`BigQueryBackend.execute`: the core execution pipeline
        is replaced (there is no DB-API cursor), so this method emits the
        shared ``DEBUG`` SQL record and ``INFO`` summary through
        :mod:`rhosocial.activerecord.backend.base.execution_logging`.

        Transaction semantics: every BigQuery query job commits its own
        statement asynchronously, so there is no connection-level
        commit/autocommit hook and the auto-commit phase cannot raise
        ``TransactionError``. Explicit transactions issue ``BEGIN
        TRANSACTION`` / ``COMMIT TRANSACTION`` through this method (see
        :class:`~..async_transaction.AsyncBigQueryTransactionManager`).

        Raises:
            DatabaseError: the phase-specific taxonomy error: driver
                failures are mapped by :func:`_translate_bigquery_error` and
                framework errors pass through unchanged.
        """
        from .backend import BigQueryBackend

        if options is not None:
            column_adapters = column_adapters or options.column_adapters
            column_mapping = options.column_mapping
            if options.process_result_set is not None:
                is_select = options.process_result_set
            else:
                is_select = options.stmt_type == StatementType.DQL
        else:
            column_mapping = None
            is_select = sql.strip().upper().startswith(("SELECT", "WITH"))
        stmt_type = options.stmt_type if options is not None else None
        if stmt_type is None:
            stmt_type = StatementType.DQL if is_select else StatementType.OTHER
        log_execution_start(self, sql, params, options)
        try:
            if self.config.api_endpoint:
                # Emulator REST fast path: see BigQueryBackend.execute.
                result = BigQueryBackend._execute_via_rest(
                    self, sql, params, is_select, column_adapters, column_mapping
                )
                log_result_summary(self, stmt_type, sql, result, options)
                return result
            if not self._connected or self._client is None:
                await self.connect()
            job_config = BigQueryBackend._create_job_config(params)
            job = self._client.query(sql, job_config=job_config)
            # Fail fast on job-level errors (see sync backend for rationale).
            if job.errors:
                exc = job.exception()
                if exc is not None:
                    raise exc
                # No driver exception to chain (emulator-style job errors):
                # classify the message like a status-less driver reply.
                raise _translate_job_errors(job.errors)
            if is_select:
                rows_iter = job.result()
                # See BigQueryBackend.execute: rows are converted to dicts and
                # run through type adapters / column mapping.
                adapters = column_adapters or {}
                mapping = column_mapping or {}
                rows = []
                for row in rows_iter:
                    row_dict = dict(row.items())
                    rows.append(self.remap_row_columns(self.adapt_row_types(row_dict, adapters), mapping))
                affected_rows = len(rows)
                result_data = rows
            else:
                job.result()
                affected_rows = job.num_dml_affected_rows or 0
                result_data = None
            duration = (job.ended - job.started).total_seconds() if job.started and job.ended else None
            result = QueryResult(data=result_data, affected_rows=affected_rows, duration=duration)
            log_result_summary(self, stmt_type, sql, result, options)
            return result
        except Exception as e:
            log_execution_error(self, e, options)
            self._handle_error(e)
            # _handle_error() is required to raise. The fallback keeps a
            # backend that forgot from turning a failure into a None result.
            raise DatabaseError(str(e)) from e

    # -- Client-side PK generation (see BigQueryBackend for rationale) ----------

    async def _next_pk_value(self, table: str, schema_name, pk_column: str) -> int:
        sql, params = self._next_pk_expression(table, schema_name, pk_column).to_sql()
        options = ExecutionOptions(
            stmt_type=StatementType.DQL,
            log_context=LogContext(
                operation="select",
                object_name=table,
                schema=schema_name,
            ),
        )
        result = await self.execute(sql, params, options=options)
        row = result.data[0]
        value = row.get("next_id") if isinstance(row, dict) else row[0]
        key = (schema_name, table, pk_column)
        value = max(int(value), self._pk_counters.get(key, 0) + 1)
        self._pk_counters[key] = value
        return value

    async def insert(self, options) -> QueryResult:
        from dataclasses import replace

        pk = options.primary_key
        data = options.data
        if pk and isinstance(pk, str) and data.get(pk) is None:
            new_id = await self._next_pk_value(options.table, options.schema_name, pk)
            options = replace(options, data={**data, pk: new_id})
            result = await super().insert(options)
            result.last_insert_id = new_id
        else:
            result = await super().insert(options)
        if result.affected_rows == 0 and self._is_emulator_mode():
            result.affected_rows = 1
        return result

    async def bulk_insert(self, options) -> QueryResult:
        from dataclasses import replace

        pk = options.primary_key
        if pk and isinstance(pk, str) and options.rows:
            columns = list(options.columns or [])
            if pk not in columns:
                # See BigQueryBackend.bulk_insert: the model layer omits unset
                # pk fields from the column list entirely.
                start = await self._next_pk_value(options.table, options.schema_name, pk)
                count = len(options.rows)
                self._pk_counters[(options.schema_name, options.table, pk)] = start + count - 1
                new_rows = [list(row) + [start + i] for i, row in enumerate(options.rows)]
                options = replace(options, columns=columns + [pk], rows=new_rows)
                result = await super().bulk_insert(options)
                result.last_insert_id = start
            else:
                idx = columns.index(pk)
                missing = [i for i, row in enumerate(options.rows)
                           if idx < len(row) and row[idx] is None]
                if missing:
                    start = await self._next_pk_value(options.table, options.schema_name, pk)
                    self._pk_counters[(options.schema_name, options.table, pk)] = start + len(missing) - 1
                    new_rows = [list(row) for row in options.rows]
                    for offset, row_idx in enumerate(missing):
                        new_rows[row_idx][idx] = start + offset
                    options = replace(options, rows=new_rows)
                    result = await super().bulk_insert(options)
                    result.last_insert_id = start
                else:
                    result = await super().bulk_insert(options)
        else:
            result = await super().bulk_insert(options)
        if result.affected_rows == 0 and self._is_emulator_mode():
            result.affected_rows = len(options.rows)
        return result

    async def bulk_update(self, options) -> QueryResult:
        # See BigQueryBackend.bulk_update: explicit ELSE branch per CASE.
        from rhosocial.activerecord.backend.base.operations import execution_log_context
        from rhosocial.activerecord.backend.expression import (
            Column, Parameter, UpdateStatement, ComparisonPredicate, InPredicate,
        )
        from rhosocial.activerecord.backend.expression.functions import CaseExpression
        from rhosocial.activerecord.backend.expression.objects import Table

        pk_col = Column(self.dialect, options.pk_column)
        assignments = {}
        for field_name, values in options.field_values.items():
            cases = []
            for pk_val, field_val in zip(options.pk_values, values):  # noqa: B905 - Python 3.8 has no zip(strict=)
                condition = ComparisonPredicate(self.dialect, "=", pk_col, Parameter(self.dialect, pk_val))
                result_expr = Parameter(self.dialect, field_val)
                cases.append((condition, result_expr))
            assignments[field_name] = CaseExpression(
                self.dialect, cases=cases, else_result=Column(self.dialect, field_name),
            )
        pk_parameters = Parameter(self.dialect, options.pk_values)
        where_predicate = InPredicate(self.dialect, pk_col, pk_parameters)
        update_expr = UpdateStatement(
            dialect=self.dialect,
            # One construction whether or not a dataset was given; see
            # BigQueryBackend.bulk_update.
            table=Table(
                self.dialect, options.table, schema_name=options.schema_name
            ),
            assignments=assignments,
            where=where_predicate,
        )
        sql, params = update_expr.to_sql()
        exec_options = ExecutionOptions(
            stmt_type=StatementType.DML,
            column_adapters=options.column_adapters,
            column_mapping=options.column_mapping,
            log_context=execution_log_context(options, "bulk_update"),
        )
        result = await self.execute(sql, params, options=exec_options)
        if options.auto_commit:
            await self._handle_auto_commit_if_needed()
        if result.affected_rows == 0 and self._is_emulator_mode():
            result.affected_rows = len(options.pk_values or [])
        return result

    # -- Emulator DML row-count fallback (see BigQueryBackend) -------------------

    def _is_emulator_mode(self) -> bool:
        return bool(self.config.api_endpoint)

    async def _count_matching(self, table: str, schema_name, where):
        if where is None:
            return None
        sql, params = self._count_expression(table, schema_name, where).to_sql()
        options = ExecutionOptions(
            stmt_type=StatementType.DQL,
            log_context=LogContext(
                operation="count",
                object_name=table,
                schema=schema_name,
            ),
        )
        result = await self.execute(sql, params, options=options)
        if not result.data:
            return None
        row = result.data[0]
        value = row.get("n") if isinstance(row, dict) else row[0]
        return int(value)

    async def update(self, options) -> QueryResult:
        matched = None
        if self._is_emulator_mode():
            matched = await self._count_matching(options.table, options.schema_name, options.where)
        result = await super().update(options)
        if result.affected_rows == 0 and matched:
            result.affected_rows = matched
        return result

    async def delete(self, options) -> QueryResult:
        matched = None
        if self._is_emulator_mode():
            matched = await self._count_matching(options.table, options.schema_name, options.where)
        result = await super().delete(options)
        if result.affected_rows == 0 and matched:
            result.affected_rows = matched
        return result

    def _handle_error(self, error: Exception) -> None:
        """Translate a driver exception into a taxonomy error and raise it.

        Delegates to :func:`~.backend._translate_bigquery_error` so the sync
        and async backends classify identically; the original driver error
        stays chained as the cause. Framework errors are re-raised unchanged,
        preserving their phase-specific type.
        """
        if isinstance(error, DatabaseError):
            raise error
        raise _translate_bigquery_error(error) from error

    async def _handle_auto_commit(self) -> None:
        """No-op: a BigQuery query job commits its own statement.

        There is no connection-level commit or autocommit hook, so the
        auto-commit phase has no failure mode and never raises
        ``TransactionError``. Explicit transactions are driven with
        ``BEGIN TRANSACTION`` / ``COMMIT TRANSACTION`` statements by
        :class:`~..async_transaction.AsyncBigQueryTransactionManager`.
        """

    def _classify_error(self, error: Exception) -> str:
        """Return the legacy category name for *error*.

        Kept for callers that used this method before the taxonomy split;
        :func:`~.backend._translate_bigquery_error` is authoritative.
        """
        return _classify_bigquery_error(error)

    def get_server_version(self) -> Tuple[int, ...]:
        return self._version

    async def get_current_schema(self) -> Optional[str]:
        """Raise: BigQuery does not expose a current schema.

        A dataset is bound per query rather than tracked as session state, so
        it cannot be read back from the server. No dataset is inferred from the
        connection config either -- that would be a guess about which of the
        configured datasets is meant.
        """

        raise UnsupportedFeatureError(
            self.dialect.name,
            "reading the current schema",
            "A dataset is bound per query rather than tracked as session "
            "state, so it cannot be read back from the server. Pass "
            "schema_name explicitly instead.",
        )

    async def introspect_and_adapt(self) -> None:
        """See :meth:`BigQueryBackend.introspect_and_adapt`."""
        if not self._client:
            return
        try:
            dataset_name = self.config.dataset
            if dataset_name:
                self._client.get_dataset(dataset_name)
            else:
                list(self._client.list_datasets(max_results=1))
            self.log(logging.DEBUG, "BigQuery introspection completed")
        except Exception as e:
            self.log(logging.WARNING, f"BigQuery introspection failed: {e}")
