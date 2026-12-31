"""The connection pool, and the two ways to open a transaction."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.dialects.mysql import insert
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from athena.database.models import Base, GuildSettings

RECYCLE_CONNECTIONS_AFTER_SECONDS = 1_800
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def connect_options(url: URL) -> dict[str, bool]:
    """Let MySQL's default login work without TLS, but only if the database is on this machine."""
    return {"allow_public_key_retrieval": url.host in LOCAL_HOSTS}


class Database:
    def __init__(self, url: str) -> None:
        self._engine = create_async_engine(
            url,
            connect_args=connect_options(make_url(url)),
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

    @asynccontextmanager
    async def guild_transaction(self, guild_id: int) -> AsyncIterator[AsyncSession]:
        """A transaction that changes a server's data. A server only gets one at a time.

        Locking players one by one isn't enough. MySQL finds them through the elo index, so it can
        skip someone whose elo another transaction just changed.
        """
        lock_server = (
            insert(GuildSettings)
            .values(guild_id=guild_id)
            .on_duplicate_key_update(guild_id=guild_id)
        )

        async with self.transaction() as session:
            await session.execute(lock_server)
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
