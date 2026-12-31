"""The context every command gets. A bot-wide check keeps commands inside servers."""

from typing import TYPE_CHECKING

import discord
from discord.ext import commands

if TYPE_CHECKING:
    from athena.bot import AthenaBot

    class GuildContext(commands.Context[AthenaBot]):
        """A context that's always in a server, so these are never None."""

        author: discord.Member
        guild: discord.Guild
        me: discord.Member

else:
    GuildContext = commands.Context
