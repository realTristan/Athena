"""Parties, for people who want to queue together."""

import discord
from discord import app_commands
from discord.ext import commands

from athena.access import requires
from athena.bot import AthenaBot
from athena.context import GuildContext
from athena.domain.enums import Access
from athena.errors import AthenaError
from athena.ui.embeds import info_embed, success_embed
from athena.ui.party_invite import PartyInvite
from athena.ui.queue_embeds import player_list
from athena.ui.usage import send_group_usage

CANNOT_INVITE_BOTS = "You can't invite a bot."


class PartyCog(commands.Cog, name="Parties"):
    def __init__(self, bot: AthenaBot) -> None:
        self.services = bot.services
        self.parties = bot.services.parties

    @commands.hybrid_group(
        name="party",
        aliases=["team"],
        description="Queue together with other players",
        invoke_without_command=True,
    )
    @requires(Access.PLAYER)
    async def party(self, ctx: GuildContext) -> None:
        await send_group_usage(ctx)

    @party.command(name="create", description="Start a party")
    @requires(Access.PLAYER)
    async def create(self, ctx: GuildContext) -> None:
        await self.parties.create(ctx.guild.id, ctx.author.id)
        await ctx.send(embed=success_embed(f"{ctx.author.mention} started a party."))

    @party.command(name="invite", aliases=["inv"], description="Invite a player to your party")
    @app_commands.describe(user="Who to invite")
    @requires(Access.PLAYER)
    async def invite(self, ctx: GuildContext, user: discord.Member) -> None:
        if user.bot:
            raise AthenaError(CANNOT_INVITE_BOTS)

        await self.parties.check_invite(
            ctx.guild.id, ctx.channel.id, leader_id=ctx.author.id, user_id=user.id
        )

        invite = PartyInvite(
            self.services, lobby_id=ctx.channel.id, leader=ctx.author, invitee=user
        )
        await invite.send(ctx)

    @party.command(name="leave", description="Leave your party, or disband it if you lead it")
    @requires(Access.PLAYER)
    async def leave(self, ctx: GuildContext) -> None:
        disbanded = await self.parties.leave(ctx.guild.id, ctx.author.id)
        result = "disbanded their party" if disbanded else "left the party"

        await ctx.send(embed=success_embed(f"{ctx.author.mention} {result}."))

    @party.command(name="kick", aliases=["remove"], description="Kick a player from your party")
    @app_commands.describe(user="Who to kick")
    @requires(Access.PLAYER)
    async def kick(self, ctx: GuildContext, user: discord.Member) -> None:
        await self.parties.kick(ctx.guild.id, leader_id=ctx.author.id, user_id=user.id)
        await ctx.send(embed=success_embed(f"{user.mention} was kicked from the party."))

    @party.command(name="show", description="Show your party, or someone else's")
    @app_commands.describe(user="Whose party to show")
    @requires(Access.PLAYER)
    async def show(self, ctx: GuildContext, user: discord.Member | None = None) -> None:
        member = user or ctx.author
        party = self.parties.show(ctx.guild.id, member.id)

        # The leader is always the first one in the list.
        await ctx.send(embed=info_embed(player_list(party.members), title=f"Party [{party.size}]"))


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(PartyCog(bot))
