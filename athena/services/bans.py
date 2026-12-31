"""Queue bans. An expired ban counts as no ban."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from athena.constants import MAX_BAN_REASON_LENGTH
from athena.database.connection import Database
from athena.database.models import Ban
from athena.domain.names import clean_text, mention
from athena.errors import AthenaError
from athena.services.guilds import lock_guild

DEFAULT_REASON = "No reason given"


def utc_now() -> datetime:
    """The current time the way MySQL stores it: UTC, with no timezone attached."""
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


async def find_active_ban(session: AsyncSession, guild_id: int, user_id: int) -> Ban | None:
    ban = await session.get(Ban, (guild_id, user_id))

    if ban is None or ban.expires_at <= utc_now():
        return None

    return ban


class BanService:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def ban(
        self,
        guild_id: int,
        user_id: int,
        *,
        length: timedelta,
        reason: str | None,
        banned_by: int,
    ) -> Ban:
        ban_reason = clean_text(
            reason or DEFAULT_REASON, what="reason", max_length=MAX_BAN_REASON_LENGTH
        )
        ban = Ban(
            guild_id=guild_id,
            user_id=user_id,
            expires_at=utc_now() + length,
            reason=ban_reason,
            banned_by=banned_by,
        )

        async with self._database.transaction() as session:
            await lock_guild(session, guild_id)

            if await find_active_ban(session, guild_id, user_id) is not None:
                raise AthenaError(f"{mention(user_id)} is already banned.")

            return await session.merge(ban)

    async def unban(self, guild_id: int, user_id: int) -> None:
        async with self._database.transaction() as session:
            await lock_guild(session, guild_id)
            ban = await find_active_ban(session, guild_id, user_id)

            if ban is None:
                raise AthenaError(f"{mention(user_id)} isn't banned.")

            await session.delete(ban)
