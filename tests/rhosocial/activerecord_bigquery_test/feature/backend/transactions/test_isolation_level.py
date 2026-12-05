# tests/rhosocial/activerecord_bigquery_test/feature/backend/transactions/test_isolation_level.py
"""The dialect's isolation-level answer and the managers that apply it.

BigQuery transactions always run under snapshot isolation and ``BEGIN
TRANSACTION`` has no isolation-level clause, so the dialect declares
``SNAPSHOT`` only.  Accepting a level therefore sends no SQL: the begin path
records exactly the documented ``BEGIN TRANSACTION`` / ``COMMIT TRANSACTION``
pair.  A level the engine cannot request is refused before any SQL is sent,
and the previously accepted level stays in place.

Primary source (fetched 2026-12-05):
https://cloud.google.com/bigquery/docs/transactions -- the page describes
"snapshot isolation" and ``BEGIN TRANSACTION``, and contains neither
"isolation level" nor ``SET TRANSACTION``.  Corroboration only: the local
goccy emulator (port 9050) rejects ``SET TRANSACTION ISOLATION LEVEL READ
COMMITTED`` and ``... SERIALIZABLE`` with ``failed to analyze: Statement not
supported: SetTransactionStatement``, while ``BEGIN TRANSACTION`` / ``COMMIT
TRANSACTION`` are accepted.
"""

import pytest
from rhosocial.activerecord.backend.errors import UnsupportedIsolationLevelError
from rhosocial.activerecord.backend.expression.statements.transaction import (
    SetTransactionStatement,
)
from rhosocial.activerecord.backend.transaction import IsolationLevel

from rhosocial.activerecord.backend.impl.bigquery.async_transaction import (
    AsyncBigQueryTransactionManager,
)
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect
from rhosocial.activerecord.backend.impl.bigquery.transaction import (
    BigQueryTransactionManager,
)


class _RecordingBackend:
    """A backend stand-in that records the SQL the manager executes."""

    def __init__(self):
        self.dialect = BigQueryDialect()
        self.sql = []

    def execute(self, sql, *args, **kwargs):
        self.sql.append(sql)


class _AsyncRecordingBackend(_RecordingBackend):
    async def execute(self, sql, *args, **kwargs):
        self.sql.append(sql)


@pytest.fixture
def dialect():
    return BigQueryDialect()


@pytest.fixture
def manager():
    return BigQueryTransactionManager(_RecordingBackend())


@pytest.fixture
def async_manager():
    return AsyncBigQueryTransactionManager(_AsyncRecordingBackend())


class TestDialectAnswer:
    """``SNAPSHOT`` is the engine's fixed behaviour; nothing else is requestable."""

    @pytest.mark.parametrize("level", list(IsolationLevel))
    def test_only_snapshot_is_declared(self, dialect, level):
        levels = dialect.supported_isolation_levels()
        assert (level in levels) is (level is IsolationLevel.SNAPSHOT)

    def test_the_declared_set_is_snapshot_alone(self, dialect):
        levels = dialect.supported_isolation_levels()
        assert levels == (IsolationLevel.SNAPSHOT,)
        for level in (
            IsolationLevel.SERIALIZABLE,
            IsolationLevel.REPEATABLE_READ,
            IsolationLevel.READ_COMMITTED,
            IsolationLevel.READ_UNCOMMITTED,
        ):
            assert level not in levels

    def test_begin_carries_no_isolation_clause(self, dialect):
        assert dialect.supports_isolation_level_in_begin() is False
        with pytest.raises(NotImplementedError, match="does not support SET TRANSACTION"):
            SetTransactionStatement(dialect).to_sql()


class TestManagerSetter:
    """The setter applies the dialect's answer and keeps state on refusal."""

    def test_accepts_snapshot_without_sending_sql(self, manager):
        backend = manager.connection
        manager.isolation_level = IsolationLevel.SNAPSHOT
        assert manager.isolation_level is IsolationLevel.SNAPSHOT
        assert backend.sql == []

    def test_refuses_read_committed_and_keeps_level(self, manager):
        manager.isolation_level = IsolationLevel.SNAPSHOT
        with pytest.raises(UnsupportedIsolationLevelError) as exc:
            manager.isolation_level = IsolationLevel.READ_COMMITTED
        assert exc.value.isolation_level == "READ_COMMITTED"
        assert exc.value.backend == "BigQuery"
        assert manager.isolation_level is IsolationLevel.SNAPSHOT
        assert manager.connection.sql == []

    def test_refusal_from_unset_leaves_level_unset(self, manager):
        with pytest.raises(UnsupportedIsolationLevelError):
            manager.isolation_level = IsolationLevel.READ_COMMITTED
        assert manager.isolation_level is None
        assert manager.connection.sql == []


class TestManagerBeginPath:
    """Accepting ``SNAPSHOT`` sends only the documented begin/commit pair."""

    def test_snapshot_transaction_renders_no_isolation_statement(self, manager):
        with manager.transaction(IsolationLevel.SNAPSHOT):
            pass
        assert manager.connection.sql == ["BEGIN TRANSACTION", "COMMIT TRANSACTION"]

    def test_refused_level_sends_no_sql(self, manager):
        with pytest.raises(UnsupportedIsolationLevelError):
            with manager.transaction(IsolationLevel.READ_COMMITTED):
                pass
        assert manager.connection.sql == []


class TestAsyncManager:
    """The async manager applies the same answer and the same begin path."""

    async def test_accepts_snapshot_without_sending_sql(self, async_manager):
        async_manager.isolation_level = IsolationLevel.SNAPSHOT
        assert async_manager.isolation_level is IsolationLevel.SNAPSHOT
        assert async_manager.connection.sql == []

    async def test_refuses_read_committed_and_keeps_level(self, async_manager):
        async_manager.isolation_level = IsolationLevel.SNAPSHOT
        with pytest.raises(UnsupportedIsolationLevelError) as exc:
            async_manager.isolation_level = IsolationLevel.READ_COMMITTED
        assert exc.value.isolation_level == "READ_COMMITTED"
        assert exc.value.backend == "BigQuery"
        assert async_manager.isolation_level is IsolationLevel.SNAPSHOT
        assert async_manager.connection.sql == []

    async def test_snapshot_transaction_renders_no_isolation_statement(self, async_manager):
        async with async_manager.transaction(IsolationLevel.SNAPSHOT):
            pass
        assert async_manager.connection.sql == [
            "BEGIN TRANSACTION",
            "COMMIT TRANSACTION",
        ]

    async def test_refused_level_sends_no_sql(self, async_manager):
        with pytest.raises(UnsupportedIsolationLevelError):
            async with async_manager.transaction(IsolationLevel.READ_COMMITTED):
                pass
        assert async_manager.connection.sql == []
