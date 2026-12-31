"""Registering and renaming."""

import re

import discord
from discord import app_commands
from discord.ext import commands
from discord.utils import escape_markdown

from athena.access import get_access, requires
from athena.actions.members import drop_from_games, give_role, sync_players
from athena.bot import AthenaBot
from athena.context import GuildContext
from athena.database.models import GuildSettings
from athena.domain.enums import Access
from athena.domain.names import channel_mention, default_player_name
from athena.errors import AthenaError
from athena.ui.embeds import success_embed

RENAMING_IS_OFF = "Renaming yourself is turned off here. Ask a mod to do it."
BOTS_CANNOT_REGISTER = "Bots can't register."

USER_OR_ROLE_MENTION = re.compile(r"<@[!&]?\d+>")


def check_no_mention(name: str, other_command: str) -> None:
    """Catch `=register @user`, which would register the author with that as their name."""
    if USER_OR_ROLE_MENTION.search(name):
        raise AthenaError(
            f"That one's only for yourself. Use `{other_command} @user name` for someone else."
        )


class PlayersCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.services = bot.services

    @commands.hybrid_command(aliases=["reg"], description="Register so you can play")
    @app_commands.describe(name="The name to play under. Leave it out to use your Discord name")
    @requires(Access.PLAYER)
    async def register(self, ctx: GuildContext, *, name: str | None = None) -> None:
        settings = await self.services.guilds.settings(ctx.guild.id)
        await self._check_register_channel(ctx, settings)

        if name is not None:
            check_no_mention(name, f"{ctx.bot.prefix}forceregister")

        await self._register(ctx, settings, ctx.author, name)

    @commands.hybrid_command(description="Register someone else")
    @app_commands.describe(
        user="Who to register", name="The name to give them. Leave it out to use their Discord name"
    )
    @requires(Access.MOD)
    async def forceregister(
        self, ctx: GuildContext, user: discord.Member, *, name: str | None = None
    ) -> None:
        settings = await self.services.guilds.settings(ctx.guild.id)
        await self._register(ctx, settings, user, name)

    @commands.hybrid_command(
        aliases=["unreg"], description="Unregister a player and delete their stats"
    )
    @app_commands.describe(user="Who to unregister")
    @requires(Access.ADMIN)
    async def unregister(self, ctx: GuildContext, user: discord.User) -> None:
        await self.services.players.unregister(ctx.guild.id, user.id)
        await drop_from_games(self.services, ctx.guild.id, user.id)

        await ctx.send(embed=success_embed(f"{user.mention} isn't registered anymore."))

    @commands.hybrid_command(description="Change your name")
    @app_commands.describe(name="Your new name")
    @requires(Access.PLAYER)
    async def rename(self, ctx: GuildContext, *, name: str) -> None:
        await self._check_can_rename(ctx)
        check_no_mention(name, f"{ctx.bot.prefix}forcerename")

        await self._rename(ctx, ctx.author, name)

    @commands.hybrid_command(aliases=["fr"], description="Change someone else's name")
    @app_commands.describe(user="Who to rename", name="Their new name")
    @requires(Access.MOD)
    async def forcerename(self, ctx: GuildContext, user: discord.Member, *, name: str) -> None:
        await self._rename(ctx, user, name)

    async def _is_mod(self, member: discord.Member) -> bool:
        return await get_access(self.services, member) >= Access.MOD

    async def _check_register_channel(self, ctx: GuildContext, settings: GuildSettings) -> None:
        channel_id = settings.register_channel_id

        if channel_id is None or channel_id == ctx.channel.id:
            return

        if not await self._is_mod(ctx.author):
            raise AthenaError(f"You can only register in {channel_mention(channel_id)}.")

    async def _check_can_rename(self, ctx: GuildContext) -> None:
        settings = await self.services.guilds.settings(ctx.guild.id)

        if not settings.self_rename and not await self._is_mod(ctx.author):
            raise AthenaError(RENAMING_IS_OFF)

    async def _register(
        self,
        ctx: GuildContext,
        settings: GuildSettings,
        member: discord.Member,
        name: str | None,
    ) -> None:
        if member.bot:
            raise AthenaError(BOTS_CANNOT_REGISTER)

        await ctx.defer()

        # Not the display name, because that can be an old nickname with the elo in it.
        player_name = name or default_player_name(member.global_name or member.name)
        player = await self.services.players.register(ctx.guild.id, member.id, player_name)

        if settings.register_role_id is not None:
            await give_role(member, settings.register_role_id)

        await sync_players(self.services, ctx.guild, [player])

        shown_name = escape_markdown(player.name)
        await ctx.send(embed=success_embed(f"{member.mention} is registered as **{shown_name}**."))

    async def _rename(self, ctx: GuildContext, member: discord.Member, name: str) -> None:
        await ctx.defer()

        player = await self.services.players.rename(ctx.guild.id, member.id, name)
        await sync_players(self.services, ctx.guild, [player])

        shown_name = escape_markdown(player.name)
        await ctx.send(embed=success_embed(f"{member.mention} is now called **{shown_name}**."))


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(PlayersCog(bot))
