"""Keeping people out of the queue."""

from datetime import UTC

import discord
from discord import app_commands
from discord.ext import commands
from discord.utils import escape_markdown, format_dt

from athena.access import check_can_moderate, requires
from athena.actions.members import drop_from_games
from athena.bot import AthenaBot
from athena.context import GuildContext
from athena.domain.durations import parse_duration
from athena.domain.enums import Access
from athena.errors import AthenaError
from athena.ui.embeds import success_embed

CANNOT_UNBAN_YOURSELF = "You can't unban yourself."


class BansCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.services = bot.services

    @commands.hybrid_command(description="Ban a player from the queue")
    @app_commands.describe(
        user="Who to ban", length="How long, such as 30m, 12h or 1d12h", reason="Why they're banned"
    )
    @requires(Access.MOD)
    async def ban(
        self, ctx: GuildContext, user: discord.Member, length: str, *, reason: str | None = None
    ) -> None:
        ban_length = parse_duration(length)
        await check_can_moderate(self.services, ctx.author, user)

        ban = await self.services.bans.ban(
            ctx.guild.id, user.id, length=ban_length, reason=reason, banned_by=ctx.author.id
        )
        await drop_from_games(self.services, ctx.guild.id, user.id)

        end = format_dt(ban.expires_at.replace(tzinfo=UTC))
        shown_reason = escape_markdown(ban.reason)
        message = (
            f"{user.mention} is banned from the queue until {end}.\n"
            f"**Reason:** {shown_reason}\n"
            f"**Banned by:** {ctx.author.mention}"
        )
        await ctx.send(embed=success_embed(message))

    @commands.hybrid_command(description="Let a banned player queue again")
    @app_commands.describe(user="Who to unban")
    @requires(Access.MOD)
    async def unban(self, ctx: GuildContext, user: discord.User) -> None:
        if user.id == ctx.author.id:
            raise AthenaError(CANNOT_UNBAN_YOURSELF)

        await self.services.bans.unban(ctx.guild.id, user.id)

        await ctx.send(embed=success_embed(f"{user.mention} can queue again."))


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(BansCog(bot))
