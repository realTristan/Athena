"""The connection pool, and the one way to open a transaction."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from athena.database.models import Base

RECYCLE_CONNECTIONS_AFTER_SECONDS = 1_800


class Database:
    def __init__(self, url: str) -> None:
        self._engine = create_async_engine(
            url,
            pool_pre_ping=True,
            pool_recycle=RECYCLE_CONNECTIONS_AFTER_SECONDS,
            isolation_level="READ COMMITTED",
        )
        self._sessions = async_sessionmaker(self._engine, expire_on_commit=False)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """Commit when the block finishes, or roll everything back if it raises."""
        async with self._sessions.begin() as session:
            yield session

    async def create_tables(self) -> None:
        """Create any table that doesn't exist yet."""
        async with self._engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def drop_tables(self) -> None:
        """Delete every Athena table. Only the tests use this."""
        async with self._engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)

    async def close(self) -> None:
        await self._engine.dispose()
