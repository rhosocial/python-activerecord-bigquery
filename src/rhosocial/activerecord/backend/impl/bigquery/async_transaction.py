"""BigQuery async transaction management."""

import asyncio
from contextlib import asynccontextmanager
from typing import Optional

from rhosocial.activerecord.backend.errors import (
    IsolationLevelError,
    TransactionError,
    UnsupportedIsolationLevelError,
)
from rhosocial.activerecord.backend.suggestion.definitions.isolation_levels import (
    IsolationVerdict,
)
from rhosocial.activerecord.backend.transaction import IsolationLevel
from rhosocial.activerecord.logging.defaults import get_logger


class AsyncBigQueryTransactionManager:
    def __init__(self, backend):
        self.connection = backend
        self._savepoint_counter = 0
        self._active = False
        self._isolation_level: Optional[IsolationLevel] = None
        self._owner_task = None  # Which async task opened the transaction

    @property
    def is_active(self) -> bool:
        """Whether this session is inside a transaction opened here."""
        return self._active

    def _validate_isolation_level(self, level: Optional[IsolationLevel]) -> None:
        """Refuse a level the dialect cannot request, before any SQL is sent."""
        if level is None:
            return
        dialect = self.connection.dialect
        if dialect.suggest_isolation_levels().verdict(level) is not IsolationVerdict.LISTED:
            raise UnsupportedIsolationLevelError(
                level.name,
                dialect.name,
            )

    @property
    def isolation_level(self) -> Optional[IsolationLevel]:
        """The level this manager has accepted; BigQuery has no clause to send."""
        return self._isolation_level

    @isolation_level.setter
    def isolation_level(self, level: Optional[IsolationLevel]) -> None:
        if self.is_active:
            raise IsolationLevelError("Cannot change isolation level during active transaction")
        self._validate_isolation_level(level)
        self._isolation_level = level

    @asynccontextmanager
    async def transaction(self, isolation_level: Optional[IsolationLevel] = None):
        # A requested level is checked even when this call joins an outer
        # transaction: the caller learns the refusal instead of believing the
        # level took effect. Accepting SNAPSHOT emits no SQL -- the engine
        # already provides snapshot isolation and BEGIN TRANSACTION has no
        # isolation-level clause.
        if isolation_level is not None:
            self._validate_isolation_level(isolation_level)
        # BigQuery allows one transaction per session. A nested request joins
        # the outer transaction instead of issuing a second BEGIN, and leaving
        # the nested block must not clear the outer transaction's state.
        if self._active:
            owner = asyncio.current_task()
            if self._owner_task is not None and self._owner_task is not owner:
                raise TransactionError(
                    "this connection's transaction is owned by another task; one "
                    "connection cannot serve two concurrent transactions. Give each "
                    "task its own connection."
                )
            yield self
            return
        self._owner_task = asyncio.current_task()
        try:
            await self.connection.execute("BEGIN TRANSACTION")
            self._active = True
            yield self
            await self.connection.execute("COMMIT TRANSACTION")
        except Exception:
            try:
                await self.connection.execute("ROLLBACK TRANSACTION")
            except Exception:
                # The original exception must propagate; a backend that
                # rejects ROLLBACK (e.g. the emulator) should not mask it.
                get_logger("rhosocial.activerecord.transaction").warning(
                    "Failed to roll back BigQuery transaction", exc_info=True
                )
            raise
        finally:
            self._active = False
            self._owner_task = None

    async def rollback(self) -> None:
        """Roll back the transaction this manager opened, if any.

        Used by ``disconnect()``: a session that is going away must not leave
        an open transaction behind. The manager stops considering itself active
        even when the statement fails -- the session is discarded either way.
        """
        if not self._active:
            return
        try:
            await self.connection.execute("ROLLBACK TRANSACTION")
        finally:
            self._active = False
            self._owner_task = None

    @asynccontextmanager
    async def savepoint(self, name: Optional[str] = None):
        self._savepoint_counter += 1
        name = name or f"sp_{self._savepoint_counter}"
        yield
