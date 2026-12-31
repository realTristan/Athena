"""How buttons, menus and forms tell someone that something went wrong."""

import logging
from typing import Any

import discord

from athena.discord_errors import DISCORD_ERRORS
from athena.errors import AthenaError
from athena.ui.embeds import error_embed

logger = logging.getLogger(__name__)

UNEXPECTED_ERROR = "Something went wrong on my end. Try again in a bit."
SERVER_ONLY = "That only works in a server."


def member_of(interaction: discord.Interaction[Any]) -> discord.Member:
    """The server member who clicked."""
    if not isinstance(interaction.user, discord.Member):
        raise AthenaError(SERVER_ONLY)

    return interaction.user


async def reply_to_error(interaction: discord.Interaction[Any], error: Exception) -> None:
    """Show an error to the person who clicked, and nobody else."""
    message = UNEXPECTED_ERROR

    if isinstance(error, AthenaError):
        message = error.message
    else:
        logger.error("An interaction failed.", exc_info=error)

    embed = error_embed(message)

    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except DISCORD_ERRORS as reply_error:
        logger.info("Couldn't tell someone about an error: %s", reply_error)
