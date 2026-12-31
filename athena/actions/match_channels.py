"""The category a match gets, with one text and two voice channels."""

import logging
from collections.abc import Iterable, Sequence

import discord

from athena.database.models import Match
from athena.discord_errors import DISCORD_ERRORS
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


async def store_category(
    services: Services, match: Match, category: discord.CategoryChannel
) -> None:
    """Remember the category. If that fails it's deleted, since nothing else would find it."""
    try:
        await services.matches.set_category(match.id, category.id)
    except Exception:
        await delete_channels(match, [category])
        raise


async def create_match_channels(services: Services, guild: discord.Guild, match: Match) -> None:
    """Create the channels, and store the category right away so it can always be cleaned up."""
    overwrites = match_overwrites(guild, match)

    try:
        category = await guild.create_category(f"Match #{match.number}", overwrites=overwrites)
    except DISCORD_ERRORS as error:
        logger.warning("Couldn't create the category for match %s: %s", match.id, error)
        return

    await store_category(services, match, category)

    created: list[discord.abc.GuildChannel] = [category]

    try:
        text_channel = await guild.create_text_channel(
            f"match-{match.number}", category=category, overwrites=overwrites
        )
        created.append(text_channel)

        for name in VOICE_CHANNEL_NAMES:
            voice_channel = await guild.create_voice_channel(
                name, category=category, overwrites=overwrites
            )
            created.append(voice_channel)
    except DISCORD_ERRORS as error:
        logger.warning("Couldn't create the channels for match %s: %s", match.id, error)

    await delete_if_already_over(services, match, created)


async def delete_if_already_over(
    services: Services, match: Match, created: Sequence[discord.abc.GuildChannel]
) -> None:
    """Clean up if someone finished the match while its channels were still being made.

    The new channels might not be in the cache yet, so this uses the ones Discord returned.
    """
    latest = await services.matches.get(match.guild_id, match.number)

    if latest.status is MatchStatus.ONGOING:
        return

    if await delete_channels(match, reversed(created)):
        await services.matches.set_category(match.id, None)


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
    except DISCORD_ERRORS as error:
        logger.warning("Couldn't update the channels for match %s: %s", match.id, error)


async def delete_channel(channel: discord.abc.GuildChannel) -> None:
    try:
        await channel.delete()
    except discord.NotFound:
        logger.info("Channel %s was already deleted.", channel.id)


async def delete_channels(match: Match, channels: Iterable[discord.abc.GuildChannel]) -> bool:
    """Returns whether they're all gone. Put the category last, so a failure keeps it around."""
    try:
        for channel in channels:
            await delete_channel(channel)
    except DISCORD_ERRORS as error:
        logger.warning("Couldn't delete the channels for match %s: %s", match.id, error)
        return False

    return True


async def delete_match_channels(services: Services, guild: discord.Guild, match: Match) -> None:
    """Delete a match's category. If Discord refuses, its id is kept so it isn't lost track of."""
    if match.category_id is None:
        return

    category = find_category(guild, match)

    if category is not None and not await delete_channels(match, (*category.channels, category)):
        return

    await services.matches.set_category(match.id, None)
