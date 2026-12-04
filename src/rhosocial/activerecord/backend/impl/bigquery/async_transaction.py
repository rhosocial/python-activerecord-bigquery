"""BigQuery async transaction management."""

from contextlib import asynccontextmanager
from typing import Optional

from rhosocial.activerecord.logging.defaults import get_logger


class AsyncBigQueryTransactionManager:
    def __init__(self, backend):
        self.connection = backend
        self._savepoint_counter = 0
        self._active = False

    @property
    def is_active(self) -> bool:
        """Whether this session is inside a transaction opened here."""
        return self._active

    @asynccontextmanager
    async def transaction(self, isolation_level: Optional[str] = None):
        # BigQuery allows one transaction per session. A nested request joins
        # the outer transaction instead of issuing a second BEGIN, and leaving
        # the nested block must not clear the outer transaction's state.
        if self._active:
            yield self
            return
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

    @asynccontextmanager
    async def savepoint(self, name: Optional[str] = None):
        self._savepoint_counter += 1
        name = name or f"sp_{self._savepoint_counter}"
        yield
