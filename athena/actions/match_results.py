"""Changing a match, shared by the commands and the buttons."""

from collections.abc import Sequence

import discord

from athena.actions.match_channels import delete_match_channels, update_match_channels
from athena.actions.members import sync_players
from athena.database.models import Match
from athena.domain.enums import TeamColour
from athena.services.container import Services


async def report_match(
    services: Services, guild: discord.Guild, number: int, winner: TeamColour
) -> Match:
    result = await services.matches.report(guild.id, number, winner)

    await sync_players(services, guild, result.players)
    await delete_match_channels(services, guild, result.match)
    return result.match


async def cancel_match(services: Services, guild: discord.Guild, number: int) -> Match:
    match = await services.matches.cancel(guild.id, number)

    await delete_match_channels(services, guild, match)
    return match


async def undo_match(services: Services, guild: discord.Guild, number: int) -> Match:
    """Reopen a match. Channels that couldn't be deleted earlier stay, since it's on again."""
    result = await services.matches.undo(guild.id, number)

    await sync_players(services, guild, result.players)
    return result.match


async def replace_player(
    services: Services, guild: discord.Guild, number: int, *, leaving_id: int, joining_id: int
) -> Match:
    match = await services.matches.replace(
        guild.id, number, leaving_id=leaving_id, joining_id=joining_id
    )

    await update_match_channels(guild, match)
    return match


async def rollback_player(services: Services, guild: discord.Guild, user_id: int) -> Sequence[int]:
    """Undo every match someone won. Returns the match numbers."""
    result = await services.matches.rollback(guild.id, user_id)

    await sync_players(services, guild, result.players)
    return result.match_numbers
