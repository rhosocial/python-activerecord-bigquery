"""BigQuery synchronous backend implementation."""
import builtins
import logging
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from rhosocial.activerecord.backend.base import StorageBackend, ensure_reconnect_allowed
from rhosocial.activerecord.backend.base.execution_logging import (
    log_execution_error, log_execution_start, log_execution_summary,
)
from rhosocial.activerecord.backend.errors import (
    ConnectionError, DatabaseError, IntegrityError, OperationalError, QueryError,
    attach_diagnostics,
)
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
from ..transaction import BigQueryTransactionManager
from .qualified_names import BigQueryQualifiedNameMixin

# One read timeout for every REST call. A stalled emulator used to hold a
# teardown for 120s, leaving tables behind so the next CREATE collided and
# every following teardown stalled again. Short, overridable for real GCP.
_READ_TIMEOUT = float(os.environ.get("BIGQUERY_READ_TIMEOUT", "20"))


class ExecutionSummaryCursor:
    """Cursor stand-in for the shared execution summary.

    BigQuery has no DB-API cursor: the affected-row count already lives on
    the :class:`~rhosocial.activerecord.backend.result.QueryResult`.  The
    shared summary helper only reads ``rowcount``, so the count is exposed
    through that one attribute instead of duplicating the helper.
    """

    __slots__ = ("rowcount",)

    def __init__(self, rowcount: int) -> None:
        self.rowcount = rowcount


def log_result_summary(
    backend: Any,
    stmt_type: StatementType,
    sql: str,
    result: QueryResult,
    options: Optional[ExecutionOptions],
) -> None:
    """Emit the shared ``INFO`` summary for one completed BigQuery execution.

    The canonical DEBUG SQL line and INFO DML/DQL/DDL/TCL summary stay in
    :mod:`rhosocial.activerecord.backend.base.execution_logging`; this
    adapter only supplies the row count and rows BigQuery already returned.
    """
    log_execution_summary(
        backend,
        stmt_type,
        sql,
        ExecutionSummaryCursor(result.affected_rows or 0),
        result.data,
        result.duration or 0.0,
        options,
    )


def _default_dataset_reference(config: Any) -> Optional[str]:
    """Return the client's default dataset as ``project.dataset``, if configured.

    A BigQuery client resolves an unqualified table name only when a default
    dataset is bound to it.  The shared testsuite (and any caller that names a
    relation without a dataset) writes ``CREATE TABLE `users` ...``, so the
    configured ``dataset`` has to become the connection's default rather than
    being remembered only for introspection.

    ``project`` is included when the configured dataset is a bare name:
    ``bigquery.Client`` accepts either spelling, while the REST
    ``jobs.query`` endpoint's ``defaultDataset`` takes a reference object, and
    both paths should agree on which namespace is meant.
    """
    dataset = config.dataset
    if not dataset:
        return None
    if "." in dataset:
        return dataset
    project = config.project
    return f"{project}.{dataset}" if project else dataset


# -- Driver error taxonomy ----------------------------------------------------
# google-cloud-bigquery 3.x reports service failures as
# ``google.api_core.exceptions`` instances carrying an HTTP status in
# ``code``. Recognition follows the taxonomy rule of status/class first and
# message text second: the class decides the category, and a message only
# refines a 4xx/5xx reply that the class alone cannot place.
#
# BigQuery has no deadlock or lock-wait concept. Concurrent DML is serialized
# by the service or rejected with a 409 ``Aborted`` reply, which is mapped to
# a transient ``OperationalError`` -- this backend never raises
# ``DeadlockError`` or ``LockError``.

_INTEGRITY_MESSAGE_HINTS = (
    "already exists",
    "constraint",
    "duplicate",
    "foreign key",
    "not null",
    "primary key",
    "unique",
)
_QUERY_MESSAGE_HINTS = (
    "failed to analyze",
    "failed to exec",
    "failed to parse",
    "invalid table",
    "no such table",
    "not found",
    "syntax error",
    "type mismatch",
    "unrecognized column",
    "unrecognized name",
)


def _driver_status(error: Exception) -> Optional[int]:
    """Read the HTTP status a google.api_core exception carries.

    ``google.api_core.exceptions`` declare ``code`` on the exception class;
    ``isinstance(code, int)`` is true because ``HTTPStatus`` is an ``int``
    subclass. Non-driver exceptions answer ``None`` without being probed.
    """
    try:
        from google.api_core.exceptions import GoogleAPIError
    except ImportError:  # google-cloud-bigquery not installed
        return None
    code = None
    if isinstance(error, GoogleAPIError):
        # Status-bearing subclasses declare ``code`` on their class; the bare
        # GoogleAPIError does not. Read the declaration instead of probing the
        # instance for an attribute that may not exist.
        for cls in type(error).__mro__:
            if "code" in vars(cls):
                code = vars(cls)["code"]
                break
    if isinstance(code, int) and not isinstance(code, bool):
        return int(code)
    return None


def _is_transport_error(error: Exception) -> bool:
    """Whether *error* is a lost connection or a socket-level timeout."""
    if isinstance(error, (builtins.ConnectionError, builtins.TimeoutError)):
        return True
    try:
        from requests import exceptions as requests_exceptions
    except ImportError:  # google-cloud-bigquery not installed
        requests_exceptions = None
    if requests_exceptions is not None and isinstance(
        error, (requests_exceptions.ConnectionError, requests_exceptions.Timeout)
    ):
        return True
    try:
        from google.auth.exceptions import TransportError
    except ImportError:
        return False
    return isinstance(error, TransportError)


def _message_category(message: str) -> Optional[str]:
    """Classify a driver message as ``"integrity"``, ``"query"`` or ``None``."""
    lower = message.lower()
    if any(hint in lower for hint in _INTEGRITY_MESSAGE_HINTS):
        return "integrity"
    if any(hint in lower for hint in _QUERY_MESSAGE_HINTS):
        return "query"
    return None


def _translate_bigquery_error(error: Exception) -> DatabaseError:
    """Translate a BigQuery driver exception into a taxonomy error.

    The returned instance is annotated with ``operation="execute"``, the
    driver HTTP status as ``driver_code``, ``backend="bigquery"``, and an
    explicit ``transient`` flag for infrastructure failures. Callers raise it
    with ``from error`` so the original driver traceback stays chained.

    Framework :class:`DatabaseError` subclasses are returned unchanged: they
    already carry the phase-specific type (``ConnectionError``,
    ``TypeConversionError``, ``TransactionError`` ...) and re-translating them
    would flatten that type into a generic ``DatabaseError``.

    Mapping (HTTP status / api_core class -> taxonomy error):

    * 401 ``Unauthorized`` / ``Unauthenticated``, 403 ``Forbidden`` /
      ``PermissionDenied`` -> ``DatabaseError`` (no retry).
    * 404 ``NotFound`` -> ``QueryError`` (unknown table, dataset or column).
    * 409 ``AlreadyExists`` / ``Conflict`` -> ``IntegrityError``; 409
      ``Aborted`` -> transient ``OperationalError`` (no lock semantics).
    * 429 ``TooManyRequests`` / ``ResourceExhausted``, 503
      ``ServiceUnavailable``, 504 ``GatewayTimeout`` / ``DeadlineExceeded``,
      500 ``InternalServerError`` -> transient ``OperationalError``.
    * 400 ``BadRequest`` / ``InvalidArgument`` / ``FailedPrecondition`` ->
      ``QueryError``, or ``IntegrityError`` when the message names a
      constraint or an already-existing object.
    * Connection/socket failures -> ``ConnectionError`` (transient).
    * Anything else -> ``DatabaseError``.
    """
    if isinstance(error, DatabaseError):
        # Framework errors keep their type and diagnostics. Translating them
        # again would turn ConnectionError / TypeConversionError /
        # TransactionError into a generic DatabaseError.
        return error

    status = _driver_status(error)
    message = str(error)
    operation = "execute"
    backend = "bigquery"

    try:
        from google.api_core import exceptions as gexc
    except ImportError:  # google-cloud-bigquery not installed
        gexc = None

    def translated(error_class: type, transient: Optional[bool] = None) -> DatabaseError:
        return attach_diagnostics(
            error_class(message),
            operation=operation,
            driver_code=status,
            backend=backend,
            transient=transient,
        )

    if _is_transport_error(error):
        return translated(ConnectionError, transient=True)

    if status in (401, 403):
        # Authentication and permission refusals do not improve on retry.
        return translated(DatabaseError, transient=False)

    if status == 404:
        return translated(QueryError)

    if status == 409:
        if gexc is not None and isinstance(error, gexc.Aborted):
            # BigQuery has no deadlock/lock-wait concept: an aborted job is
            # a transient concurrency outcome, not a lock error.
            return translated(OperationalError, transient=True)
        return translated(IntegrityError)

    if status in (429, 503, 504):
        return translated(OperationalError, transient=True)

    if status is not None and status >= 500:
        # BigQuery (and the emulator) reports query-analysis failures as
        # jobInternalError 500s; refine those by message before declaring
        # the reply transient.
        category = _message_category(message)
        if category == "integrity":
            return translated(IntegrityError)
        if category == "query":
            return translated(QueryError)
        return translated(OperationalError, transient=True)

    if status is not None and 400 <= status < 500:
        if _message_category(message) == "integrity":
            return translated(IntegrityError)
        return translated(QueryError)

    if gexc is not None and isinstance(error, gexc.GoogleAPIError):
        # Driver errors without an HTTP status (emulator REST replies,
        # wrapped job errors) still get the message fallback.
        category = _message_category(message)
        if category == "integrity":
            return translated(IntegrityError)
        if category == "query":
            return translated(QueryError)
    return translated(DatabaseError)


def _translate_job_errors(errors: Any) -> DatabaseError:
    """Create the taxonomy error for a job that reported ``errors``.

    The google client normally surfaces job failures through
    ``job.exception()``, but some implementations (notably
    goccy/bigquery-emulator) only populate ``job.errors``. The list carries
    the driver's own verdict in its message, so it is fed through the same
    message refinement the translator applies to status-less
    ``GoogleAPIError`` replies: a query-analysis failure becomes a
    ``QueryError`` instead of a bare ``DatabaseError``.
    """
    message = str(errors)
    try:
        from google.api_core.exceptions import GoogleAPIError
    except ImportError:  # driver import already succeeded in practice
        return attach_diagnostics(
            DatabaseError(message), operation="execute", backend="bigquery"
        )
    return _translate_bigquery_error(GoogleAPIError(message))


def _translate_connect_error(error: Exception) -> ConnectionError:
    """Translate a client-construction failure into a ``ConnectionError``.

    Connection acquisition has one contract type: authentication or permission
    refusals are ``ConnectionError`` with ``transient=False``, while lost
    sockets and timeouts are ``ConnectionError`` with ``transient=True``. The
    execute translator supplies the category; this wrapper only fixes the type
    and the phase label.
    """
    translated = _translate_bigquery_error(error)
    # DatabaseError declares ``transient`` as a class attribute, so the read is
    # always defined and does not need a probing lookup.
    transient = bool(translated.transient)
    return attach_diagnostics(
        ConnectionError(f"Failed to connect to BigQuery: {error}"),
        operation="connect",
        driver_code=_driver_status(error),
        backend="bigquery",
        transient=transient,
    )


def _classify_bigquery_error(error: Exception) -> str:
    """Return the legacy category string for a driver exception.

    The taxonomy translation in :func:`_translate_bigquery_error` is
    authoritative; this keeps the historical ``_classify_error`` contract
    (``connection`` / ``integrity`` / ``query`` / ``generic``) available.
    """
    translated = _translate_bigquery_error(error)
    if isinstance(translated, IntegrityError):
        return "integrity"
    if isinstance(translated, QueryError):
        return "query"
    if isinstance(translated, (ConnectionError, OperationalError)):
        return "connection"
    return "generic"


class BigQueryBackend(
    IntrospectorBackendMixin,
    BigQueryQualifiedNameMixin,
    BigQueryDataAdapterSuggestionMixin,
    BigQuerySpecificDataAdapterSuggestionMixin,
    StorageBackend,
):
    """BigQuery-specific backend (synchronous).

    ``backend.introspector`` answers metadata questions from BigQuery's
    ``INFORMATION_SCHEMA`` views; see
    :class:`~...introspection.BigQueryIntrospector`.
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
        # Serialises connect/disconnect/reconnect/ping. Re-entrant because
        # ping() holds it while _reconnect() re-enters through connect().
        self._connection_lock = threading.RLock()
        self._register_bigquery_adapters()
        # Monotonic per-column client-side PK counters (see insert()).
        self._pk_counters: Dict[Tuple, int] = {}

    def connect(self) -> None:
        with self._connection_lock:
            # Two threads that both saw "no client" must not each create one:
            # the second would overwrite the first and leak it.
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
                # ``Client`` no longer takes a ``default_dataset`` argument; the
                # dataset rides in the default query job configuration, which the
                # client merges into every query that does not set one itself.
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

    def disconnect(self) -> None:
        """Drop the client, rolling an active transaction back first.

        The client and the transaction manager are cleared in ``finally``
        even when that rollback fails: keeping a dead client installed would
        let the next statement run outside the caller's transaction.
        """
        with self._connection_lock:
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
                        manager.rollback()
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

    def ping(self, reconnect: bool = True) -> bool:
        """Check that the client can still reach the service.

        Raises:
            ConnectionLostError: If a reconnect is needed while a transaction
                is active. The transaction owns the session; replacing the
                client would split the caller's work across two sessions.
        """
        with self._connection_lock:
            if self._client is None:
                if not reconnect:
                    return False
                ensure_reconnect_allowed(self, "ping")
                try:
                    self.connect()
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
                if self._reconnect():
                    return True
                self.log(logging.WARNING, "Failed to reconnect")
                return False

    def _reconnect(self) -> bool:
        """Attempt to reconnect to BigQuery.

        Raises:
            ConnectionLostError: If a transaction owns the connection.
        """
        stale = self._client
        with self._connection_lock:
            # Another thread may have replaced the client while this one
            # waited for the lock; reconnecting again would kill a healthy one.
            if self._client is not None and self._client is not stale:
                return True
            ensure_reconnect_allowed(self, "reconnect")
            try:
                self.log(logging.INFO, "Attempting to reconnect...")
                self.disconnect()
                self.connect()
                self.log(logging.INFO, "Reconnection successful")
                return True
            except Exception as exc:
                self.log(logging.WARNING, f"Reconnection failed: {exc}")
                return False

    def _handle_error(self, error: Exception) -> None:
        """Translate a driver exception into a taxonomy error and raise it.

        The status/class-based mapping lives in
        :func:`_translate_bigquery_error`; the original driver exception is
        kept as the cause of the raised error. Framework errors are re-raised
        unchanged, preserving their phase-specific type.
        """
        if isinstance(error, DatabaseError):
            raise error
        raise _translate_bigquery_error(error) from error

    def _handle_auto_commit(self) -> None:
        """No-op: a BigQuery query job commits its own statement.

        There is no connection-level commit or autocommit hook, so the
        auto-commit phase has no failure mode and never raises
        ``TransactionError``. Explicit transactions are driven with
        ``BEGIN TRANSACTION`` / ``COMMIT TRANSACTION`` statements by
        :class:`~..transaction.BigQueryTransactionManager`.
        """

    def _classify_error(self, error: Exception) -> str:
        """Return the legacy category name for *error*.

        Kept for callers that used this method before the taxonomy split;
        :func:`_translate_bigquery_error` is authoritative.
        """
        return _classify_bigquery_error(error)

    def get_server_version(self) -> Tuple[int, ...]:
        return self._version

    def get_current_schema(self) -> Optional[str]:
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

    def introspect_and_adapt(self) -> None:
        """Introspect the BigQuery server and adapt backend capabilities.

        Verifies connectivity and (when configured) the existence of the
        target dataset. Informational only at present: BigQuery exposes a
        stable standard SQL feature set, so no dialect adjustments are made.
        Failures are logged but do not prevent usage.
        """
        if not self._client:
            return
        try:
            dataset_name = self.config.dataset
            if dataset_name:
                self._client.get_dataset(dataset_name)
            else:
                # Connection smoke test: list one dataset
                list(self._client.list_datasets(max_results=1))
            self.log(logging.DEBUG, "BigQuery introspection completed")
        except Exception as e:
            self.log(logging.WARNING, f"BigQuery introspection failed: {e}")

    @staticmethod
    def _to_param_value(value: Any) -> Any:
        """Serialize a Python scalar to the wire representation BigQuery expects.

        Query parameter values are transmitted as JSON strings (the REST
        ``QueryParameterValue.value`` field is a string); the emulator
        (goccy/bigquery-emulator) rejects numeric JSON literals outright,
        so everything non-string is stringified here.
        """
        from datetime import date, datetime, time
        from decimal import Decimal

        if value is None or isinstance(value, str):
            return value
        if isinstance(value, bool):
            return 'true' if value else 'false'
        if isinstance(value, (int, float, Decimal)):
            return str(value)
        if isinstance(value, (datetime, date, time)):
            return value.isoformat()
        import uuid
        if isinstance(value, uuid.UUID):
            return str(value)
        if isinstance(value, (bytes, bytearray)):
            # NOTE: real BigQuery expects base64 for BYTES parameters, but
            # goccy/bigquery-emulator base64-encodes the parameter string
            # a second time internally before storing it. Passing the raw
            # UTF-8 text keeps the emulator round-trip stable; binary-safe
            # payloads should use base64 against real BigQuery only.
            return bytes(value).decode("utf-8", errors="backslashreplace")
        return value

    @staticmethod
    def _create_job_config(params: Optional[Tuple]) -> Any:
        """Create a QueryJobConfig with positional query parameters."""
        if not params:
            return None
        from google.cloud import bigquery
        query_parameters = []
        for value in params:
            if isinstance(value, dict):
                query_parameters.append(bigquery.StructQueryParameter(None, *[
                    bigquery.ScalarQueryParameter(
                        k, BigQueryBackend._infer_param_type(v), BigQueryBackend._to_param_value(v)
                    )
                    for k, v in value.items()
                ]))
            elif isinstance(value, (list, tuple)):
                elem = value[0] if value else None
                query_parameters.append(bigquery.ArrayQueryParameter(
                    None,
                    BigQueryBackend._infer_param_type(elem),
                    [BigQueryBackend._to_param_value(v) for v in value]))
            else:
                query_parameters.append(bigquery.ScalarQueryParameter(
                    None,
                    BigQueryBackend._infer_param_type(value),
                    BigQueryBackend._to_param_value(value)))
        return bigquery.QueryJobConfig(query_parameters=query_parameters)

    @staticmethod
    def _infer_param_type(value: Any) -> str:
        from datetime import date, datetime, time
        from decimal import Decimal
        if isinstance(value, bool):
            return 'BOOL'
        if isinstance(value, int):
            return 'INT64'
        if isinstance(value, float):
            # The google client serializes FLOAT64 parameters back into
            # JSON numbers, which the emulator (and the REST wire format,
            # which strings for every other type) rejects; BIGNUMERIC is
            # serialized as a string and coerces to FLOAT64 in expressions.
            return 'BIGNUMERIC'
        if isinstance(value, Decimal):
            return 'BIGNUMERIC'
        if isinstance(value, datetime):
            return 'TIMESTAMP'
        if isinstance(value, date):
            return 'DATE'
        if isinstance(value, time):
            return 'TIME'
        if isinstance(value, bytes):
            return 'BYTES'
        return 'STRING'

    def execute(
        self,
        sql: str,
        params: Optional[Tuple] = None,
        returning: Optional[Any] = None,
        column_adapters: Optional[Dict] = None,
        *,
        options: Optional[Any] = None,
    ) -> QueryResult:
        """
        Execute a SQL statement against BigQuery.

        Accepts the base-class style ``options`` (ExecutionOptions) keyword.
        Statement type resolution order: options.stmt_type >
        process_result_set heuristic > SQL prefix detection.

        This backend replaces the core execution pipeline (there is no DB-API
        cursor), so it owns the two execution log records the core layer
        defines: one ``DEBUG`` record with the SQL text and redacted
        parameters, and one ``INFO`` summary.  Both come from
        :mod:`rhosocial.activerecord.backend.base.execution_logging`; the
        backend-specific part is only the row count, which BigQuery reports
        on the job rather than on a cursor.

        Transaction semantics: every BigQuery query job commits its own
        statement, so there is no connection-level commit/autocommit hook and
        the auto-commit phase cannot raise ``TransactionError``. Explicit
        transactions issue ``BEGIN TRANSACTION`` / ``COMMIT TRANSACTION``
        through this method (see
        :class:`~..transaction.BigQueryTransactionManager`).

        Raises:
            DatabaseError: the phase-specific taxonomy error: driver
                failures are mapped by :func:`_translate_bigquery_error` and
                framework errors pass through unchanged.
        """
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
            if self._is_emulator_mode():
                # Emulator fast path: one ``jobs.query`` REST call per SQL
                # statement. The full client job lifecycle (submit + poll +
                # getQueryResults) costs ~6s per statement against the
                # emulator while a single jobs.query call completes in ~2s.
                result = self._execute_via_rest(
                    sql, params, is_select, column_adapters, column_mapping
                )
                log_result_summary(self, stmt_type, sql, result, options)
                return result
            if not self._connected or self._client is None:
                self.connect()
            job_config = self._create_job_config(params)
            job = self._client.query(sql, job_config=job_config)
            # Fail fast on job-level errors before fetching results:
            # some backends (e.g. goccy/bigquery-emulator) surface failures as
            # job errors whose 500 status would otherwise be retried
            # indefinitely by result-fetch calls.
            if job.errors:
                exc = job.exception()
                if exc is not None:
                    raise exc
                # No driver exception to chain (emulator-style job errors):
                # classify the message like a status-less driver reply.
                raise _translate_job_errors(job.errors)
            if is_select:
                rows_iter = job.result()
                # The model layer expects dictionary rows keyed by column name
                # (mirroring how DB-API backends map cursor.description), so
                # BigQuery Row objects are converted to plain dicts here. Type
                # adapters and column mapping are applied like other backends.
                adapters = column_adapters or {}
                mapping = column_mapping or {}
                rows = []
                for row in rows_iter:
                    row_dict = dict(row.items())
                    rows.append(self.remap_row_columns(self.adapt_row_types(row_dict, adapters), mapping))
                affected_rows = len(rows)
                result_data = rows
            else:
                job.result()  # wait for completion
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

    @property
    def transaction_manager(self) -> BigQueryTransactionManager:
        """The backend's one transaction manager.

        It is created once: ``in_transaction`` reads its active flag, so a
        fresh manager per access would always answer "not in a transaction".
        """
        if self._transaction_manager is None:
            self._transaction_manager = BigQueryTransactionManager(self)
        return self._transaction_manager

    @property
    def dialect(self) -> BigQueryDialect:
        # Carry the configured dataset so a relation named without a schema is
        # formatted dataset-qualified (see BigQueryNamespaceMixin).
        return BigQueryDialect(
            version=self._version,
            default_dataset=self.config.dataset,
        )

    def _create_introspector(self) -> Any:
        """Return the BigQuery introspector with its own executor.

        The executor is BigQuery's: the core one drives a DB-API cursor,
        which this backend does not have -- statements run through
        ``backend.execute()`` and come back already dict-shaped.
        """
        from ..introspection import (
            BigQueryIntrospector,
            BigQueryIntrospectorExecutor,
        )

        return BigQueryIntrospector(self, BigQueryIntrospectorExecutor(self))

        # -- Emulator REST fast path ---------------------------------------------------

    @staticmethod
    def _params_to_rest(params: Optional[Tuple]) -> Optional[List[Dict]]:
        """Serialize positional parameters to the REST ``queryParameters`` JSON form."""
        if not params:
            return None
        serialized = []
        for value in params:
            if isinstance(value, dict):
                struct = {
                    k: {"value": BigQueryBackend._to_param_value(v)}
                    for k, v in value.items()
                }
                serialized.append({"parameterType": {"type": "STRUCT"}, "parameterValue": {"structValues": struct}})
            elif isinstance(value, (list, tuple)):
                elem = value[0] if value else None
                serialized.append({
                    "parameterType": {"type": "ARRAY",
                                      "arrayType": {"type": BigQueryBackend._infer_param_type(elem)}},
                    "parameterValue": {
                        "arrayValues": [{"value": BigQueryBackend._to_param_value(v)} for v in value]
                    },
                })
            else:
                serialized.append({
                    "parameterType": {"type": BigQueryBackend._infer_param_type(value)},
                    "parameterValue": {"value": BigQueryBackend._to_param_value(value)},
                })
        return serialized

    @staticmethod
    def _rest_cell_to_python(cell: Dict, field_type: str, mode: Optional[str] = None) -> Any:
        value = cell.get("v")
        if value is None:
            return None
        ftype = (field_type or "").upper()
        if (mode or "").upper() == "REPEATED":
            # goccy's REST response encodes a repeated field as a list of
            # ``{"v": element}`` cells; unwrap each element through the same
            # scalar conversion.  (The client library's own row parser does
            # this; the raw-REST fast path must do it too, or an ARRAY column
            # arrives as a list of structs.)
            return [
                BigQueryBackend._rest_cell_to_python(item, field_type)
                if isinstance(item, dict) else item
                for item in value
            ]
        if ftype in ("INTEGER", "INT64"):
            return int(value)
        if ftype in ("FLOAT", "FLOAT64"):
            return float(value)
        if ftype in ("BOOLEAN", "BOOL"):
            return str(value).lower() == "true"
        if ftype in ("NUMERIC", "DECIMAL", "BIGNUMERIC", "BIGDECIMAL"):
            from decimal import Decimal
            return Decimal(str(value))
        if ftype == "BYTES":
            import base64
            return base64.b64decode(value)
        return value

    def _rest_rows(self, body: Dict) -> List[Dict]:
        fields = (body.get("schema") or {}).get("fields") or []
        rows = []
        for raw in body.get("rows") or []:
            cells = raw.get("f") or []
            row = {}
            for i, field in enumerate(fields):
                cell = cells[i] if i < len(cells) else {}
                row[field.get("name")] = BigQueryBackend._rest_cell_to_python(
                    cell, (field or {}).get("type"), (field or {}).get("mode")
                )
            rows.append(row)
        return rows

    _REST_SESSION = None  # shared requests.Session for the emulator fast path

    @classmethod
    def _rest_session(cls):
        if cls._REST_SESSION is None:
            import requests
            from requests.adapters import HTTPAdapter

            session = requests.Session()
            # The emulator closes idle keep-alive connections. A shared pooled
            # connection then comes back as ConnectionResetError(10054), which
            # requests retries three times with backoff before surfacing. A
            # fresh connection per call costs ~1ms on loopback and removes the
            # whole failure cascade. No retries on a single-use connection.
            session.headers["Connection"] = "close"
            session.mount("http://", HTTPAdapter(max_retries=0))
            session.mount("https://", HTTPAdapter(max_retries=0))
            cls._REST_SESSION = session
        return cls._REST_SESSION

    def _execute_via_rest(self, sql: str, params: Optional[Tuple], is_select: bool,
                          column_adapters: Optional[Dict], column_mapping: Optional[Dict]) -> QueryResult:
        import time as _time

        # Access through the class explicitly: this method is also invoked
        # with an AsyncBigQueryBackend instance (see async fast path).
        session = BigQueryBackend._rest_session()
        endpoint = str(self.config.api_endpoint).rstrip("/")
        project = self.config.project or "test"
        url = f"{endpoint}/bigquery/v2/projects/{project}/queries"
        request = {"query": sql, "useLegacySql": False, "timeoutMs": 30000, "maxResults": 10000}
        # Unqualified relation names (``users``, not ``test_query_basic.users``)
        # resolve through the request's default dataset, matching what the
        # client-side default job configuration does on the real endpoint.
        dataset_name = self.config.dataset
        if dataset_name:
            project_id = self.config.project or project
            request["defaultDataset"] = {
                "projectId": project_id,
                "datasetId": dataset_name,
            }
        if params:
            # Apply the backend's default type adapters to parameters (the
            # same role ``prepare_parameters`` plays in the DB-API pipeline):
            # e.g. list/dict values become JSON strings, matching the string
            # columns the emulator actually stores them in.
            suggestions = self.suggest_data_adapters().table
            converted = []
            for value in params:
                entry = suggestions.get(type(value))
                if entry is not None and entry.value is not None:
                    adapter, db_type = entry.value
                    value = adapter.to_database(value, db_type)
                converted.append(value)
            params = tuple(converted)
        serialized = BigQueryBackend._params_to_rest(params)
        if serialized is not None:
            request["queryParameters"] = serialized
            request["parameterMode"] = "POSITIONAL"

        start = _time.perf_counter()
        response = session.post(url, json=request, timeout=(10, _READ_TIMEOUT))
        duration = _time.perf_counter() - start
        body = response.json()
        if response.status_code != 200 or body.get("error"):
            error_info = body.get("error") or {}
            message = error_info.get("message") or response.text
            BigQueryBackend._raise_http_error(response.status_code, message)

        result_data = None
        affected_rows = 0
        if is_select:
            adapters = column_adapters or {}
            mapping = column_mapping or {}
            rows = [
                self.remap_row_columns(self.adapt_row_types(row, adapters), mapping)
                for row in BigQueryBackend._rest_rows(self, body)
            ]
            # Follow pagination if the emulator ever splits results.
            page_token = body.get("pageToken")
            job_ref = body.get("jobReference") or {}
            job_id = job_ref.get("jobId")
            while page_token and job_id:
                job_project = job_ref.get("projectId", project)
                page_url = f"{endpoint}/bigquery/v2/projects/{job_project}/queries/{job_id}"
                page = session.get(page_url, params={"pageToken": page_token, "maxResults": 10000},
                                   timeout=(10, _READ_TIMEOUT))
                pbody = page.json()
                if page.status_code != 200:
                    message = (pbody.get("error") or {}).get("message") or page.text
                    BigQueryBackend._raise_http_error(page.status_code, message)
                rows.extend(
                    self.remap_row_columns(self.adapt_row_types(row, adapters), mapping)
                    for row in BigQueryBackend._rest_rows(self, pbody)
                )
                page_token = pbody.get("pageToken")
            result_data = rows
            affected_rows = len(rows)
        else:
            num = body.get("numDmlAffectedRows")
            affected_rows = int(num) if num is not None else 0
        return QueryResult(data=result_data, affected_rows=affected_rows, duration=duration)

    @staticmethod
    def _raise_http_error(status: int, message: str):
        """Map an emulator HTTP error response onto the google exception types
        that :func:`_translate_bigquery_error` understands."""
        from google.api_core import exceptions as gexc

        if status == 400:
            raise gexc.BadRequest(message)
        if status == 401:
            raise gexc.Unauthorized(message)
        if status == 403:
            raise gexc.Forbidden(message)
        if status == 404:
            raise gexc.NotFound(message)
        if status == 409:
            raise gexc.AlreadyExists(message)
        if status == 429:
            raise gexc.TooManyRequests(message)
        if status == 503:
            raise gexc.ServiceUnavailable(message)
        if status == 504:
            raise gexc.GatewayTimeout(message)
        if status >= 500:
            raise gexc.InternalServerError(message)
        raise gexc.GoogleAPIError(f"HTTP {status}: {message}")

    # -- Client-side PK generation -------------------------------------------------
    # BigQuery has neither AUTO_INCREMENT/IDENTITY columns nor a RETURNING
    # clause, so there is no server-side way to learn the key of a newly
    # inserted row. Following the same "client-side id" strategy used by
    # backends without key generation (e.g. ClickHouse in the core dialect
    # docs), the backend fills a ``None`` single-column primary key with
    # ``MAX(pk) + 1`` before executing the INSERT and reports the generated
    # value through ``QueryResult.last_insert_id``. This is best-effort and
    # only intended for single-writer workloads.

    def _next_pk_value(self, table: str, schema_name: Optional[str], pk_column: str) -> int:
        key = (schema_name, table, pk_column)
        sql, params = self._next_pk_expression(table, schema_name, pk_column).to_sql()
        options = ExecutionOptions(
            stmt_type=StatementType.DQL,
            log_context=LogContext(
                operation="select",
                object_name=table,
                schema=schema_name,
            ),
        )
        result = self.execute(sql, params, options=options)
        row = result.data[0]
        value = row.get("next_id") if isinstance(row, dict) else row[0]
        # Stay monotonic across deletes: MAX(pk)+1 reuses the id of a just
        # deleted single row, which breaks ActiveRecord semantics like
        # "save after delete must produce a new id".
        value = max(int(value), self._pk_counters.get(key, 0) + 1)
        self._pk_counters[key] = value
        return value

    def insert(self, options) -> QueryResult:
        from dataclasses import replace

        pk = options.primary_key
        data = options.data
        if pk and isinstance(pk, str) and data.get(pk) is None:
            new_id = self._next_pk_value(options.table, options.schema_name, pk)
            options = replace(options, data={**data, pk: new_id})
            # ``data`` on the options copy now holds the generated id, but the
            # model layer keeps its own prepared dict (with the pk still None),
            # so it will pick the value up from ``last_insert_id``.
            result = super().insert(options)
            result.last_insert_id = new_id
        else:
            result = super().insert(options)
        if result.affected_rows == 0 and self._is_emulator_mode():
            # The emulator never reports DML row counts; a successful INSERT
            # statement inserted all of its rows by definition.
            result.affected_rows = 1
        return result

    def bulk_insert(self, options) -> QueryResult:
        from dataclasses import replace

        pk = options.primary_key
        if pk and isinstance(pk, str) and options.rows:
            columns = list(options.columns or [])
            if pk not in columns:
                # The model layer omits unset (None) fields from the column
                # list entirely; append the pk column and generate ids for
                # every row. The model layer then assigns ``last_insert_id
                # + j`` back onto the records, which matches the sequential
                # ids generated here.
                start = self._next_pk_value(options.table, options.schema_name, pk)
                count = len(options.rows)
                self._pk_counters[(options.schema_name, options.table, pk)] = start + count - 1
                new_rows = [list(row) + [start + i] for i, row in enumerate(options.rows)]
                options = replace(options, columns=columns + [pk], rows=new_rows)
                result = super().bulk_insert(options)
                result.last_insert_id = start
            else:
                idx = columns.index(pk)
                missing = [i for i, row in enumerate(options.rows)
                           if idx < len(row) and row[idx] is None]
                if missing:
                    start = self._next_pk_value(options.table, options.schema_name, pk)
                    self._pk_counters[(options.schema_name, options.table, pk)] = start + len(missing) - 1
                    new_rows = [list(row) for row in options.rows]
                    for offset, row_idx in enumerate(missing):
                        new_rows[row_idx][idx] = start + offset
                    options = replace(options, rows=new_rows)
                    result = super().bulk_insert(options)
                    result.last_insert_id = start
                else:
                    result = super().bulk_insert(options)
        else:
            result = super().bulk_insert(options)
        if result.affected_rows == 0 and self._is_emulator_mode():
            result.affected_rows = len(options.rows)
        return result

    def bulk_update(self, options) -> QueryResult:
        # Generate the CASE-WHEN bulk UPDATE with an explicit ``ELSE <col>``
        # per assignment: without it the expression yields NULL on unmatched
        # rows, and the BigQuery analyzer rejects an untyped NULL CASE result
        # ("Value of type INT64 cannot be assigned to ..."). Reusing the
        # column itself is also the safe semantics.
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
            # One construction whether or not a dataset was given. The
            # conditional branch here existed only to avoid passing
            # ``schema_name=None``, which is not a special case: it is the
            # connection's default dataset.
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
        result = self.execute(sql, params, options=exec_options)
        if options.auto_commit:
            self._handle_auto_commit_if_needed()
        if result.affected_rows == 0 and self._is_emulator_mode():
            # The emulator reports no DML row count; the statement touched
            # exactly the rows whose pk was in the batch.
            result.affected_rows = len(options.pk_values or [])
        return result

    # -- Emulator DML row-count fallback -----------------------------------------
    # goccy/bigquery-emulator never populates ``numDmlAffectedRows``. When the
    # configured endpoint points at an emulator (``api_endpoint`` set), the
    # backend compensates for UPDATE/DELETE by running the same WHERE clause
    # as a ``SELECT COUNT(*)`` probe before the mutation.

    def _is_emulator_mode(self) -> bool:
        return bool(self.config.api_endpoint)

    def _count_matching(self, table: str, schema_name: Optional[str], where) -> Optional[int]:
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
        result = self.execute(sql, params, options=options)
        if not result.data:
            return None
        row = result.data[0]
        value = row.get("n") if isinstance(row, dict) else row[0]
        return int(value)

    def update(self, options) -> QueryResult:
        matched = None
        if self._is_emulator_mode():
            matched = self._count_matching(options.table, options.schema_name, options.where)
        result = super().update(options)
        if result.affected_rows == 0 and matched:
            result.affected_rows = matched
        return result

    def delete(self, options) -> QueryResult:
        matched = None
        if self._is_emulator_mode():
            matched = self._count_matching(options.table, options.schema_name, options.where)
        result = super().delete(options)
        if result.affected_rows == 0 and matched:
            result.affected_rows = matched
        return result

    def get_type_adapters(self) -> List["SQLTypeAdapter"]:
        """Return the adapter instances this backend provides.

        This is a plain inventory: it says which adapters exist for this backend.
        It carries no suggestion/default/priority semantics; the caller decides.

        Two sources the backend already owns are combined: the adapter registry
        (every adapter registered for this backend, including ones that carry
        no default suggestion) and the adapters named by
        :meth:`suggest_data_adapters`. Instances are deduplicated by
        class -- ``(module, qualname)`` -- and sorted by that pair, so the order
        is deterministic and a new list is returned on every call.
        """
        adapters = list(self.adapter_registry.get_all_adapters().values())
        adapters.extend(
            entry.value[0]
            for entry in self.suggest_data_adapters().table.values()
            if entry.value is not None
        )
        unique: Dict[Tuple[str, str], SQLTypeAdapter] = {}
        for adapter in adapters:
            adapter_cls = type(adapter)
            unique.setdefault((adapter_cls.__module__, adapter_cls.__qualname__), adapter)
        return [unique[key] for key in sorted(unique)]

    def _register_bigquery_adapters(self):
        from ..adapters import (
            BigQueryBitStringAdapter, BigQueryGeometryAdapter,
            BigQueryIPAddressAdapter, BigQueryMacAddressAdapter, BigQueryRangeAdapter,
            BigQueryStructAdapter, BigQueryArrayAdapter,
            BigQueryJSONAdapter, BigQueryDecimalAdapter,
            BigQueryTimestampAdapter, BigQueryVectorAdapter,
        )
        for adapter in [
            BigQueryBitStringAdapter(), BigQueryGeometryAdapter(),
            BigQueryIPAddressAdapter(), BigQueryMacAddressAdapter(), BigQueryRangeAdapter(),
            BigQueryStructAdapter(), BigQueryArrayAdapter(),
            BigQueryJSONAdapter(), BigQueryDecimalAdapter(),
            BigQueryTimestampAdapter(), BigQueryVectorAdapter(),
        ]:
            for py_type, driver_types in adapter.supported_types.items():
                for driver_type in driver_types:
                    self.adapter_registry.register(adapter, py_type, driver_type, allow_override=True)
