"""Forgets whatever was deleted in Discord, also if that happened while Athena was offline."""

import logging
from contextlib import suppress

import discord

from athena.actions.members import drop_from_games
from athena.database.models import EloRole, GuildSettings, Lobby
from athena.errors import AthenaError
from athena.services.container import Services

logger = logging.getLogger(__name__)


async def forget_member(services: Services, guild_id: int, user_id: int) -> None:
    """Leaving the server deletes a player's stats."""
    with suppress(AthenaError):
        await services.players.unregister(guild_id, user_id)

    await drop_from_games(services, guild_id, user_id)


async def forget_channel(services: Services, guild_id: int, channel_id: int) -> None:
    await services.guilds.forget_channel(guild_id, channel_id)

    with suppress(AthenaError):
        await services.lobbies.delete(guild_id, channel_id)


def find_available_guild(client: discord.Client, guild_id: int) -> discord.Guild | None:
    """Look the server up again after waiting, because a reconnect replaces the cached one."""
    guild = client.get_guild(guild_id)

    if guild is None or guild.unavailable:
        return None

    return guild


def missing_roles(
    guild: discord.Guild, settings: GuildSettings, elo_roles: list[EloRole]
) -> set[int]:
    settings_roles = (settings.register_role_id, settings.mod_role_id, settings.admin_role_id)
    role_ids = {*settings_roles, *(elo_role.role_id for elo_role in elo_roles)}

    return {
        role_id for role_id in role_ids if role_id is not None and guild.get_role(role_id) is None
    }


def missing_channels(
    guild: discord.Guild, settings: GuildSettings, lobbies: list[Lobby]
) -> set[int]:
    settings_channels = (settings.register_channel_id, settings.match_log_channel_id)
    channel_ids = {*settings_channels, *(lobby.channel_id for lobby in lobbies)}

    return {
        channel_id
        for channel_id in channel_ids
        if channel_id is not None and guild.get_channel(channel_id) is None
    }


def has_left(client: discord.Client, guild_id: int, user_id: int) -> bool:
    """Only true if the whole member list is known, so nobody loses their stats by mistake."""
    guild = find_available_guild(client, guild_id)

    return guild is not None and guild.chunked and guild.get_member(user_id) is None


async def clean_up_roles_and_channels(
    client: discord.Client, services: Services, guild_id: int
) -> None:
    settings = await services.guilds.settings(guild_id)
    elo_roles = await services.guilds.elo_roles(guild_id)
    lobbies = await services.lobbies.all(guild_id)

    guild = find_available_guild(client, guild_id)

    if guild is None:
        return

    role_ids = missing_roles(guild, settings, elo_roles)
    channel_ids = missing_channels(guild, settings, lobbies)

    for role_id in role_ids:
        await services.guilds.forget_role(guild_id, role_id)

    for channel_id in channel_ids:
        await forget_channel(services, guild_id, channel_id)


async def clean_up_members(client: discord.Client, services: Services, guild_id: int) -> None:
    for user_id in await services.players.user_ids(guild_id):
        if has_left(client, guild_id, user_id):
            await forget_member(services, guild_id, user_id)


async def clean_up_guilds(client: discord.Client, services: Services) -> None:
    """Safe to run again and again. A server that fails doesn't stop the others."""
    guild_ids = [guild.id for guild in client.guilds]

    for guild_id in guild_ids:
        try:
            await clean_up_roles_and_channels(client, services, guild_id)
            await clean_up_members(client, services, guild_id)
        except Exception:
            logger.exception("Couldn't clean up server %s.", guild_id)
