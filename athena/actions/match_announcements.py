"""What happens on Discord once a queue has turned into a match."""

import logging

import discord

from athena.actions.match_channels import create_match_channels
from athena.database.models import Match
from athena.discord_errors import DISCORD_ERRORS
from athena.services.container import Services
from athena.ui.match_buttons import match_buttons
from athena.ui.match_embeds import match_embed

logger = logging.getLogger(__name__)


async def post_in_lobby(lobby: discord.abc.Messageable, match: Match) -> None:
    try:
        await lobby.send(embed=match_embed(match))
    except DISCORD_ERRORS as error:
        logger.warning("Couldn't show match %s in its lobby: %s", match.id, error)


async def post_in_match_log(guild: discord.Guild, channel_id: int, match: Match) -> None:
    channel = guild.get_channel_or_thread(channel_id)

    if not isinstance(channel, discord.abc.Messageable):
        logger.warning("Match log channel %s doesn't exist.", channel_id)
        return

    try:
        await channel.send(embed=match_embed(match), view=match_buttons(match.number))
    except DISCORD_ERRORS as error:
        logger.warning("Couldn't post match %s in the match log: %s", match.id, error)


async def announce_match(
    services: Services, guild: discord.Guild, match: Match, lobby: discord.abc.Messageable
) -> None:
    """Show a new match and set up its channels. The match counts even if Discord refuses.

    A command passes its context as the lobby, so this also answers the command.
    """
    await post_in_lobby(lobby, match)

    settings = await services.guilds.settings(guild.id)

    if settings.match_channels:
        await create_match_channels(services, guild, match)

    if settings.match_log_channel_id is not None:
        await post_in_match_log(guild, settings.match_log_channel_id, match)
