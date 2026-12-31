"""Keeps Discord nicknames and elo roles in line with the database.

Discord can refuse any of these, for example for the server owner. That's logged and skipped,
because it shouldn't stop a match from being reported.
"""

import asyncio
import logging
from collections.abc import Iterable, Sequence
from weakref import WeakValueDictionary

import discord

from athena.database.models import EloRole, Player
from athena.discord_errors import DISCORD_ERRORS
from athena.domain.names import nickname_for
from athena.services.container import Services

logger = logging.getLogger(__name__)

# A lock disappears by itself once nobody's using it.
member_locks: WeakValueDictionary[tuple[int, int], asyncio.Lock] = WeakValueDictionary()


async def drop_from_games(services: Services, guild_id: int, user_id: int) -> None:
    """Take someone out of their queue and party, for example when they're banned."""
    await services.queues.drop_player(guild_id, user_id)
    await services.parties.drop_player(guild_id, user_id)


async def update_nickname(member: discord.Member, player: Player) -> None:
    nickname = nickname_for(player.name, player.elo)

    if member.nick == nickname:
        return

    try:
        await member.edit(nick=nickname)
    except DISCORD_ERRORS as error:
        logger.info("Couldn't change the nickname of %s: %s", member.id, error)


async def give_role(member: discord.Member, role_id: int) -> None:
    role = member.guild.get_role(role_id)

    if role is None or role in member.roles:
        return

    try:
        await member.add_roles(role)
    except DISCORD_ERRORS as error:
        logger.info("Couldn't give role %s to %s: %s", role_id, member.id, error)


async def take_role(member: discord.Member, role_id: int) -> None:
    role = member.guild.get_role(role_id)

    if role is None or role not in member.roles:
        return

    try:
        await member.remove_roles(role)
    except DISCORD_ERRORS as error:
        logger.info("Couldn't take role %s from %s: %s", role_id, member.id, error)


async def update_elo_roles(member: discord.Member, elo: int, elo_roles: Sequence[EloRole]) -> None:
    """Give every role the player has enough elo for, and take the rest."""
    for elo_role in elo_roles:
        if elo >= elo_role.elo_level:
            await give_role(member, elo_role.role_id)
        else:
            await take_role(member, elo_role.role_id)


def lock_for(member: discord.Member) -> asyncio.Lock:
    return member_locks.setdefault((member.guild.id, member.id), asyncio.Lock())


async def sync_member(
    services: Services, member: discord.Member, elo_roles: Sequence[EloRole]
) -> None:
    """Use the latest stats, one update at a time, so an older update can't win."""
    async with lock_for(member):
        player = await services.players.find(member.guild.id, member.id)

        if player is None:
            return

        await update_nickname(member, player)
        await update_elo_roles(member, player.elo, elo_roles)


async def sync_players(services: Services, guild: discord.Guild, players: Iterable[Player]) -> None:
    """Update the nickname and elo roles of everyone whose stats changed."""
    elo_roles = await services.guilds.elo_roles(guild.id)

    for player in players:
        member = guild.get_member(player.user_id)

        if member is not None:
            await sync_member(services, member, elo_roles)
