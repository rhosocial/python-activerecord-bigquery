# tests/rhosocial/activerecord_bigquery_test/feature/backend/transactions/test_reconnect_guards_unit.py
"""Database-free tests for the BigQuery reconnect, disconnect and ownership guards.

The core helper under test:

- ``ensure_reconnect_allowed`` refuses to replace a connection that an active
  transaction owns (``ConnectionLostError``).

BigQuery's transaction managers are local rather than core's, so their
owner-thread/owner-task refusal is asserted here too: a second thread or task
must not join another's ``BEGIN TRANSACTION``. No BigQuery service is needed.
"""

import asyncio
import threading

import pytest

from rhosocial.activerecord.backend.errors import (
    ConnectionLostError,
    TransactionError,
)
from rhosocial.activerecord.backend.impl.bigquery.async_transaction import (
    AsyncBigQueryTransactionManager,
)
from rhosocial.activerecord.backend.impl.bigquery.backend.async_backend import (
    AsyncBigQueryBackend,
)
from rhosocial.activerecord.backend.impl.bigquery.backend.backend import (
    BigQueryBackend,
)
from rhosocial.activerecord.backend.impl.bigquery.transaction import (
    BigQueryTransactionManager,
)


def _make_backend() -> BigQueryBackend:
    """Build a sync backend without creating a client."""
    return BigQueryBackend(project="test", dataset="test")


def _make_async_backend() -> AsyncBigQueryBackend:
    """Build an async backend without creating a client."""
    return AsyncBigQueryBackend(project="test", dataset="test")


class _DeadClient:
    """Client double whose liveness probe fails."""

    def dataset(self, name):
        return name

    def list_dataset_refs(self, dataset_ref):
        raise RuntimeError("service is gone")


class _Manager:
    """Transaction manager double with an explicit active flag."""

    def __init__(self, is_active: bool = False, rollback_error: Exception = None):
        self.is_active = is_active
        self.rollback_error = rollback_error
        self.rollback_calls = 0

    def rollback(self):
        self.rollback_calls += 1
        if self.rollback_error is not None:
            raise self.rollback_error


class _AsyncManager(_Manager):
    async def rollback(self):
        self.rollback_calls += 1
        if self.rollback_error is not None:
            raise self.rollback_error


class _RecordingBackend:
    """Backend stand-in: the managers only need an execute sink."""

    def __init__(self):
        self.sql = []

    def execute(self, sql, *args, **kwargs):
        self.sql.append(sql)


class _AsyncRecordingBackend(_RecordingBackend):
    async def execute(self, sql, *args, **kwargs):
        self.sql.append(sql)


class TestSyncReconnectGuard:
    """The sync backend must never replace a transaction's client."""

    def test_connection_lock_is_reentrant(self):
        backend = _make_backend()
        with backend._connection_lock:
            with backend._connection_lock:
                pass

    def test_connect_is_idempotent(self):
        backend = _make_backend()
        client = _DeadClient()
        backend._client = client

        backend.connect()

        assert backend._client is client

    def test_ping_refuses_reconnect_inside_transaction(self):
        backend = _make_backend()
        backend._client = _DeadClient()
        backend._transaction_manager = _Manager(is_active=True)

        with pytest.raises(ConnectionLostError):
            backend.ping(reconnect=True)

        assert backend._client is not None

    def test_ping_reconnects_when_idle(self):
        backend = _make_backend()
        backend._client = _DeadClient()
        fresh = _DeadClient()

        def fake_reconnect():
            backend._client = fresh
            return True

        backend._reconnect = fake_reconnect

        assert backend.ping(reconnect=True) is True
        assert backend._client is fresh

    def test_ping_returns_false_when_idle_reconnect_fails(self):
        backend = _make_backend()
        backend._client = _DeadClient()
        backend._reconnect = lambda: False

        assert backend.ping(reconnect=True) is False

    def test_disconnect_rolls_back_and_clears_after_rollback_failure(self):
        backend = _make_backend()
        backend._client = _DeadClient()
        manager = _Manager(is_active=True, rollback_error=RuntimeError("session is gone"))
        backend._transaction_manager = manager

        backend.disconnect()

        assert manager.rollback_calls == 1
        assert backend._client is None
        assert backend._transaction_manager is None
        assert backend._connected is False

    def test_disconnect_without_client_clears_state(self):
        backend = _make_backend()
        backend._transaction_manager = _Manager(is_active=False)

        backend.disconnect()

        assert backend._transaction_manager is None


class TestAsyncReconnectGuard:
    """Async counterpart of the reconnect guard."""

    async def test_lock_is_created_lazily(self):
        backend = _make_async_backend()
        assert backend._connection_lock is None

        await backend.disconnect()

        assert backend._connection_lock is not None

    async def test_ping_refuses_reconnect_inside_transaction(self):
        backend = _make_async_backend()
        backend._client = _DeadClient()
        backend._transaction_manager = _AsyncManager(is_active=True)

        with pytest.raises(ConnectionLostError):
            await backend.ping(reconnect=True)

        assert backend._client is not None

    async def test_ping_reconnects_when_idle(self):
        backend = _make_async_backend()
        backend._client = _DeadClient()
        fresh = _DeadClient()

        async def fake_reconnect():
            backend._client = fresh
            return True

        backend._reconnect = fake_reconnect

        assert await backend.ping(reconnect=True) is True
        assert backend._client is fresh

    async def test_disconnect_rolls_back_and_clears_after_rollback_failure(self):
        backend = _make_async_backend()
        backend._client = _DeadClient()
        manager = _AsyncManager(is_active=True, rollback_error=RuntimeError("session is gone"))
        backend._transaction_manager = manager

        await backend.disconnect()

        assert manager.rollback_calls == 1
        assert backend._client is None
        assert backend._transaction_manager is None
        assert backend._connected is False


class TestTransactionOwnership:
    """One session cannot serve two concurrent transactions."""

    def test_second_thread_cannot_join(self):
        manager = BigQueryTransactionManager(_RecordingBackend())
        captured = {}

        def contender():
            try:
                with manager.transaction():
                    captured["joined"] = True
            except TransactionError as error:
                captured["error"] = error

        with manager.transaction():
            thread = threading.Thread(target=contender)
            thread.start()
            thread.join()

        assert "joined" not in captured
        assert isinstance(captured.get("error"), TransactionError)
        assert manager.connection.sql == ["BEGIN TRANSACTION", "COMMIT TRANSACTION"]

    def test_same_thread_may_nest(self):
        manager = BigQueryTransactionManager(_RecordingBackend())

        with manager.transaction():
            with manager.transaction():
                pass

        assert manager.connection.sql == ["BEGIN TRANSACTION", "COMMIT TRANSACTION"]

    def test_owner_is_released_after_the_transaction(self):
        manager = BigQueryTransactionManager(_RecordingBackend())
        captured = {}

        with manager.transaction():
            pass

        def contender():
            with manager.transaction():
                captured["joined"] = True

        thread = threading.Thread(target=contender)
        thread.start()
        thread.join()

        assert captured == {"joined": True}


class TestAsyncTransactionOwnership:
    """Async counterpart: a second task cannot join the owner's transaction."""

    async def test_second_task_cannot_join(self):
        manager = AsyncBigQueryTransactionManager(_AsyncRecordingBackend())
        captured = {}

        async def contender():
            try:
                async with manager.transaction():
                    captured["joined"] = True
            except TransactionError as error:
                captured["error"] = error

        async with manager.transaction():
            await asyncio.create_task(contender())

        assert "joined" not in captured
        assert isinstance(captured.get("error"), TransactionError)
        assert manager.connection.sql == ["BEGIN TRANSACTION", "COMMIT TRANSACTION"]

    async def test_same_task_may_nest(self):
        manager = AsyncBigQueryTransactionManager(_AsyncRecordingBackend())

        async with manager.transaction():
            async with manager.transaction():
                pass

        assert manager.connection.sql == ["BEGIN TRANSACTION", "COMMIT TRANSACTION"]

    async def test_owner_is_released_after_the_transaction(self):
        manager = AsyncBigQueryTransactionManager(_AsyncRecordingBackend())
        captured = {}

        async with manager.transaction():
            pass

        async def contender():
            async with manager.transaction():
                captured["joined"] = True

        await asyncio.create_task(contender())

        assert captured == {"joined": True}
