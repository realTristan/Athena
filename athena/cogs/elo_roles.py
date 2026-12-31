"""Roles players get for reaching an elo."""

import discord
from discord import app_commands
from discord.ext import commands

from athena.access import check_assignable, requires
from athena.bot import AthenaBot
from athena.constants import MAX_ELO
from athena.context import GuildContext
from athena.domain.enums import Access
from athena.domain.names import role_mention
from athena.ui.embeds import info_embed, success_embed
from athena.ui.usage import send_group_usage

NO_ELO_ROLES = "There aren't any elo roles yet."


class EloRolesCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.services = bot.services

    @commands.hybrid_group(
        invoke_without_command=True, description="Roles players get for reaching an elo"
    )
    @requires(Access.PLAYER)
    async def elorole(self, ctx: GuildContext) -> None:
        await send_group_usage(ctx)

    @elorole.command(aliases=["create", "new"], description="Add an elo role")
    @app_commands.describe(role="The role to give", elo="How much elo a player needs for it")
    @requires(Access.SERVER_ADMIN)
    async def add(
        self, ctx: GuildContext, role: discord.Role, elo: commands.Range[int, -MAX_ELO, MAX_ELO]
    ) -> None:
        check_assignable(role, ctx.author)
        await self.services.guilds.add_elo_role(ctx.guild.id, role.id, elo)

        message = f"Players with **{elo:,}** elo or more get {role.mention} after their next match."
        await ctx.send(embed=success_embed(message))

    @elorole.command(aliases=["del", "remove"], description="Delete an elo role")
    @app_commands.describe(role="The role to stop giving")
    @requires(Access.SERVER_ADMIN)
    async def delete(self, ctx: GuildContext, role: discord.Role) -> None:
        await self.services.guilds.remove_elo_role(ctx.guild.id, role.id)

        await ctx.send(embed=success_embed(f"{role.mention} isn't an elo role anymore."))

    @elorole.command(name="list", aliases=["show"], description="Show every elo role")
    @requires(Access.PLAYER)
    async def show(self, ctx: GuildContext) -> None:
        elo_roles = await self.services.guilds.elo_roles(ctx.guild.id)
        lines = [
            f"{role_mention(elo_role.role_id)} [**{elo_role.elo_level:,}**]"
            for elo_role in elo_roles
        ]

        await ctx.send(embed=info_embed("\n".join(lines) or NO_ELO_ROLES, title="Elo roles"))


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(EloRolesCog(bot))
