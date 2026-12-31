"""Joining, leaving and picking."""

import discord
from discord import app_commands
from discord.ext import commands

from athena.access import requires
from athena.actions.match_announcements import announce_match
from athena.bot import AthenaBot
from athena.context import GuildContext
from athena.domain.enums import Access
from athena.services.queues import QueueUpdate
from athena.ui.queue_embeds import queue_embed


async def reply_with_update(ctx: GuildContext, update: QueueUpdate) -> None:
    """Show the queue, or the match if that was the last step."""
    if update.match is not None:
        await announce_match(ctx.bot.services, ctx.guild, update.match, ctx)
        return

    await ctx.send(embed=queue_embed(update, ctx.bot.prefix))


class QueueCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.services = bot.services

    @commands.hybrid_command(aliases=["j"], description="Join the queue")
    @requires(Access.PLAYER)
    async def join(self, ctx: GuildContext) -> None:
        await self._join(ctx, ctx.author)

    @commands.hybrid_command(aliases=["l"], description="Leave the queue")
    @requires(Access.PLAYER)
    async def leave(self, ctx: GuildContext) -> None:
        await self._leave(ctx, ctx.author)

    @commands.hybrid_command(aliases=["fj"], description="Put a player in the queue")
    @app_commands.describe(user="Who to put in the queue")
    @requires(Access.MOD)
    async def forcejoin(self, ctx: GuildContext, user: discord.Member) -> None:
        await self._join(ctx, user)

    @commands.hybrid_command(aliases=["fl"], description="Take a player out of the queue")
    @app_commands.describe(user="Who to take out of the queue")
    @requires(Access.MOD)
    async def forceleave(self, ctx: GuildContext, user: discord.User) -> None:
        await self._leave(ctx, user)

    @commands.hybrid_command(aliases=["q"], description="Show the queue")
    @requires(Access.PLAYER)
    async def queue(self, ctx: GuildContext) -> None:
        update = await self.services.queues.show(ctx.guild.id, ctx.channel.id)
        await reply_with_update(ctx, update)

    @commands.hybrid_command(description="Clear the queue")
    @requires(Access.MOD)
    async def clear(self, ctx: GuildContext) -> None:
        update = await self.services.queues.clear(ctx.guild.id, ctx.channel.id)
        await reply_with_update(ctx, update)

    @commands.hybrid_command(aliases=["p"], description="Pick a player for your team as a captain")
    @app_commands.describe(user="Who you want on your team")
    @requires(Access.PLAYER)
    async def pick(self, ctx: GuildContext, user: discord.Member) -> None:
        await ctx.defer()

        update = await self.services.queues.pick_player(
            ctx.guild.id, ctx.channel.id, captain_id=ctx.author.id, user_id=user.id
        )
        await reply_with_update(ctx, update)

    @commands.hybrid_command(description="Pick the map as the blue captain")
    @app_commands.describe(name="The map you want to play")
    @requires(Access.PLAYER)
    async def pickmap(self, ctx: GuildContext, *, name: str) -> None:
        await ctx.defer()

        update = await self.services.queues.pick_map(
            ctx.guild.id, ctx.channel.id, captain_id=ctx.author.id, map_name=name
        )
        await reply_with_update(ctx, update)

    async def _join(self, ctx: GuildContext, member: discord.Member) -> None:
        await ctx.defer()

        update = await self.services.queues.join(ctx.guild.id, ctx.channel.id, member.id)
        await reply_with_update(ctx, update)

    async def _leave(self, ctx: GuildContext, user: discord.Member | discord.User) -> None:
        update = await self.services.queues.leave(ctx.guild.id, ctx.channel.id, user.id)
        await reply_with_update(ctx, update)


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(QueueCog(bot))
