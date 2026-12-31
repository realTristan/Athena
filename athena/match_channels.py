"""The category a match gets, with one text and two voice channels."""

import logging

import discord

from athena.database.models import Match
from athena.domain.enums import MatchStatus, TeamColour
from athena.services.container import Services

logger = logging.getLogger(__name__)

VOICE_CHANNEL_NAMES = tuple(f"{colour.label} team" for colour in TeamColour)

type Overwrites = dict[discord.Role | discord.Member | discord.Object, discord.PermissionOverwrite]


def match_overwrites(guild: discord.Guild, match: Match) -> Overwrites:
    """Only the players and Athena can talk in a match's channels."""
    allowed = discord.PermissionOverwrite(view_channel=True, connect=True, send_messages=True)
    denied = discord.PermissionOverwrite(connect=False, send_messages=False)

    overwrites: Overwrites = {guild.default_role: denied, guild.me: allowed}

    for spot in match.players:
        member = guild.get_member(spot.user_id)

        if member is not None:
            overwrites[member] = allowed

    return overwrites


def find_category(guild: discord.Guild, match: Match) -> discord.CategoryChannel | None:
    if match.category_id is None:
        return None

    channel = guild.get_channel(match.category_id)

    if not isinstance(channel, discord.CategoryChannel):
        return None

    return channel


async def create_match_channels(services: Services, guild: discord.Guild, match: Match) -> None:
    """Create the channels, and store the category right away so it can always be cleaned up."""
    overwrites = match_overwrites(guild, match)

    try:
        category = await guild.create_category(f"Match #{match.number}", overwrites=overwrites)
        await services.matches.set_category(match.id, category.id)

        await guild.create_text_channel(
            f"match-{match.number}", category=category, overwrites=overwrites
        )

        for name in VOICE_CHANNEL_NAMES:
            await guild.create_voice_channel(name, category=category, overwrites=overwrites)
    except discord.HTTPException as error:
        logger.warning("Couldn't create the channels for match %s: %s", match.id, error)

    await delete_if_already_over(services, guild, match)


async def delete_if_already_over(services: Services, guild: discord.Guild, match: Match) -> None:
    """Clean up if someone finished the match while its channels were still being made."""
    latest = await services.matches.get(guild.id, match.number)

    if latest.status is not MatchStatus.ONGOING:
        await delete_match_channels(services, guild, latest)


async def update_match_channels(guild: discord.Guild, match: Match) -> None:
    """Match the permissions to the current players, for example after a replacement."""
    category = find_category(guild, match)

    if category is None:
        return

    overwrites = match_overwrites(guild, match)

    try:
        await category.edit(overwrites=overwrites)

        for channel in category.channels:
            await channel.edit(overwrites=overwrites)
    except discord.HTTPException as error:
        logger.warning("Couldn't update the channels for match %s: %s", match.id, error)


async def delete_channel(channel: discord.abc.GuildChannel) -> None:
    try:
        await channel.delete()
    except discord.NotFound:
        logger.info("Channel %s was already deleted.", channel.id)


async def delete_match_channels(services: Services, guild: discord.Guild, match: Match) -> None:
    """Delete a match's category. If Discord refuses, its id is kept so it isn't lost track of."""
    if match.category_id is None:
        return

    category = find_category(guild, match)

    try:
        if category is not None:
            for channel in (*category.channels, category):
                await delete_channel(channel)
    except discord.HTTPException as error:
        logger.warning("Couldn't delete the channels for match %s: %s", match.id, error)
        return

    await services.matches.set_category(match.id, None)
