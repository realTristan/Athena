"""Reacting to things that change in Discord."""

from contextlib import suppress

import discord
from discord.ext import commands

from athena.bot import AthenaBot
from athena.errors import AthenaError
from athena.members import drop_from_games


def presence_text(server_count: int) -> str:
    noun = "server" if server_count == 1 else "servers"
    return f"{server_count:,} {noun}"


class EventsCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.bot = bot
        self.services = bot.services

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        await self._update_presence()

    @commands.Cog.listener()
    async def on_guild_join(self, _: discord.Guild) -> None:
        await self._update_presence()

    @commands.Cog.listener()
    async def on_guild_remove(self, _: discord.Guild) -> None:
        await self._update_presence()

    @commands.Cog.listener()
    async def on_raw_member_remove(self, payload: discord.RawMemberRemoveEvent) -> None:
        """Leaving the server deletes a player's stats."""
        with suppress(AthenaError):
            await self.services.players.unregister(payload.guild_id, payload.user.id)

        await drop_from_games(self.services, payload.guild_id, payload.user.id)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        await self.services.guilds.forget_role(role.guild.id, role.id)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self.services.guilds.forget_channel(channel.guild.id, channel.id)

        with suppress(AthenaError):
            await self.services.lobbies.delete(channel.guild.id, channel.id)

    async def _update_presence(self) -> None:
        activity = discord.Activity(
            type=discord.ActivityType.watching, name=presence_text(len(self.bot.guilds))
        )
        await self.bot.change_presence(activity=activity)


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(EventsCog(bot))
