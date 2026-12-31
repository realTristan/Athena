"""Keeps Discord nicknames and elo roles in line with the database.

Discord can refuse any of these, for example for the server owner. That's logged and skipped,
because it shouldn't stop a match from being reported.
"""

import logging
from collections.abc import Iterable, Sequence

import discord

from athena.database.models import EloRole, Player
from athena.domain.names import nickname_for
from athena.services.container import Services

logger = logging.getLogger(__name__)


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
    except discord.HTTPException as error:
        logger.info("Couldn't change the nickname of %s: %s", member.id, error)


async def give_role(member: discord.Member, role_id: int) -> None:
    role = member.guild.get_role(role_id)

    if role is None or role in member.roles:
        return

    try:
        await member.add_roles(role)
    except discord.HTTPException as error:
        logger.info("Couldn't give role %s to %s: %s", role_id, member.id, error)


async def take_role(member: discord.Member, role_id: int) -> None:
    role = member.guild.get_role(role_id)

    if role is None or role not in member.roles:
        return

    try:
        await member.remove_roles(role)
    except discord.HTTPException as error:
        logger.info("Couldn't take role %s from %s: %s", role_id, member.id, error)


async def update_elo_roles(member: discord.Member, elo: int, elo_roles: Sequence[EloRole]) -> None:
    """Give every role the player has enough elo for, and take the rest."""
    for elo_role in elo_roles:
        if elo >= elo_role.elo_level:
            await give_role(member, elo_role.role_id)
        else:
            await take_role(member, elo_role.role_id)


async def sync_players(services: Services, guild: discord.Guild, players: Iterable[Player]) -> None:
    """Update the nickname and elo roles of everyone whose stats changed."""
    elo_roles = await services.guilds.elo_roles(guild.id)

    for player in players:
        member = guild.get_member(player.user_id)

        if member is not None:
            await update_nickname(member, player)
            await update_elo_roles(member, player.elo, elo_roles)
