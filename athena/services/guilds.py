"""Server settings and elo roles."""

from typing import TypedDict, Unpack

from sqlalchemy import delete, func, select

from athena.constants import MAX_ELO, MAX_ELO_ROLES_PER_GUILD
from athena.database.connection import Database
from athena.database.models import EloRole, GuildSettings
from athena.errors import AthenaError

ALREADY_ELO_ROLE = "That's already an elo role."
NOT_ELO_ROLE = "That's not an elo role."


class SettingsChanges(TypedDict, total=False):
    register_role_id: int | None
    register_channel_id: int | None
    match_log_channel_id: int | None
    mod_role_id: int | None
    admin_role_id: int | None
    self_rename: bool
    match_channels: bool


class GuildService:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def settings(self, guild_id: int) -> GuildSettings:
        """Read a server's settings. A server that never changed any gets the defaults."""
        async with self._database.transaction() as session:
            settings = await session.get(GuildSettings, guild_id)

        if settings is None:
            return GuildSettings(guild_id=guild_id, self_rename=True, match_channels=False)

        return settings

    async def update(self, guild_id: int, **changes: Unpack[SettingsChanges]) -> GuildSettings:
        async with self._database.guild_transaction(guild_id) as session:
            settings = await session.get_one(GuildSettings, guild_id)

            for name, value in changes.items():
                setattr(settings, name, value)

        return settings

    async def elo_roles(self, guild_id: int) -> list[EloRole]:
        """A server's elo roles, lowest elo first."""
        query = (
            select(EloRole)
            .where(EloRole.guild_id == guild_id)
            .order_by(EloRole.elo_level, EloRole.role_id)
        )

        async with self._database.transaction() as session:
            return list(await session.scalars(query))

    async def add_elo_role(self, guild_id: int, role_id: int, elo_level: int) -> None:
        if abs(elo_level) > MAX_ELO:
            raise AthenaError(f"Elo has to be between -{MAX_ELO:,} and {MAX_ELO:,}.")

        async with self._database.guild_transaction(guild_id) as session:
            if await session.get(EloRole, (guild_id, role_id)) is not None:
                raise AthenaError(ALREADY_ELO_ROLE)

            count_query = select(func.count()).where(EloRole.guild_id == guild_id)
            role_count = await session.scalar(count_query) or 0

            if role_count >= MAX_ELO_ROLES_PER_GUILD:
                raise AthenaError(f"You can't have more than {MAX_ELO_ROLES_PER_GUILD} elo roles.")

            session.add(EloRole(guild_id=guild_id, role_id=role_id, elo_level=elo_level))

    async def remove_elo_role(self, guild_id: int, role_id: int) -> None:
        async with self._database.guild_transaction(guild_id) as session:
            elo_role = await session.get(EloRole, (guild_id, role_id))

            if elo_role is None:
                raise AthenaError(NOT_ELO_ROLE)

            await session.delete(elo_role)

    async def forget_role(self, guild_id: int, role_id: int) -> None:
        """Clean up after a role is deleted in Discord."""
        async with self._database.guild_transaction(guild_id) as session:
            settings = await session.get_one(GuildSettings, guild_id)

            for name in ("register_role_id", "mod_role_id", "admin_role_id"):
                if getattr(settings, name) == role_id:
                    setattr(settings, name, None)

            await session.execute(
                delete(EloRole).where(EloRole.guild_id == guild_id, EloRole.role_id == role_id)
            )

    async def forget_channel(self, guild_id: int, channel_id: int) -> None:
        """Clean up after a channel is deleted in Discord."""
        async with self._database.guild_transaction(guild_id) as session:
            settings = await session.get_one(GuildSettings, guild_id)

            for name in ("register_channel_id", "match_log_channel_id"):
                if getattr(settings, name) == channel_id:
                    setattr(settings, name, None)
