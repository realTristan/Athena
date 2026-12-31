"""Showing, finishing and fixing matches."""

import logging
from collections.abc import Sequence
from typing import Annotated, Any

import discord
from discord import app_commands
from discord.ext import commands

from athena.access import requires
from athena.bot import AthenaBot
from athena.constants import DEFAULT_RECENT_MATCHES, MAX_RECENT_MATCHES
from athena.context import GuildContext
from athena.database.models import Match
from athena.domain.enums import Access, TeamColour
from athena.errors import AthenaError
from athena.match_actions import (
    cancel_match,
    replace_player,
    report_match,
    rollback_player,
    undo_match,
)
from athena.ui.embeds import success_embed
from athena.ui.match_embeds import NO_MATCHES, match_embed, recent_matches_embed
from athena.ui.usage import send_group_usage

logger = logging.getLogger(__name__)

MAX_LISTED_ROLLBACKS = 50
NOT_A_TEAM = "The winner has to be blue or orange."

TEAM_CHOICES = [app_commands.Choice(name=team.label, value=team.value) for team in TeamColour]

MatchNumber = commands.Range[int, 1]


class TeamConverter(commands.Converter[TeamColour]):
    async def convert(self, _ctx: commands.Context[Any], argument: str) -> TeamColour:
        try:
            return TeamColour(argument.lower())
        except ValueError:
            raise AthenaError(NOT_A_TEAM) from None


async def send_match(ctx: GuildContext, match: Match) -> None:
    """Show a match that just changed.

    Finishing a match deletes its channels, so there's nowhere to reply if that's where the
    command was used.
    """
    try:
        await ctx.send(embed=match_embed(match))
    except discord.NotFound:
        logger.info("Match %s changed, but the channel to reply in is gone.", match.id)


def rollback_text(user: discord.User, numbers: Sequence[int]) -> str:
    if not numbers:
        return f"{user.mention} doesn't have any wins to roll back."

    listed = ", ".join(f"#{number}" for number in numbers[:MAX_LISTED_ROLLBACKS])
    hidden = len(numbers) - MAX_LISTED_ROLLBACKS

    if hidden > 0:
        listed += f" and {hidden} more"

    return f"Rolled back every match {user.mention} won: {listed}."


class MatchCog(commands.Cog, name="Matches"):
    def __init__(self, bot: AthenaBot) -> None:
        self.services = bot.services

    @commands.hybrid_group(
        name="match", description="Show and manage matches", invoke_without_command=True
    )
    @requires(Access.PLAYER)
    async def match(self, ctx: GuildContext) -> None:
        await send_group_usage(ctx)

    @match.command(name="show", description="Show a match")
    @app_commands.describe(number="The match number")
    @requires(Access.PLAYER)
    async def show(self, ctx: GuildContext, number: MatchNumber) -> None:
        match = await self.services.matches.get(ctx.guild.id, number)
        await ctx.send(embed=match_embed(match))

    @match.command(name="report", description="Report who won a match")
    @app_commands.describe(number="The match number", winner="The team that won")
    @app_commands.choices(winner=TEAM_CHOICES)
    @requires(Access.MOD)
    async def report(
        self, ctx: GuildContext, number: MatchNumber, winner: Annotated[TeamColour, TeamConverter]
    ) -> None:
        await ctx.defer()

        match = await report_match(self.services, ctx.guild, number, winner)
        await send_match(ctx, match)

    @match.command(name="cancel", description="Cancel a match, so nobody gains or loses elo")
    @app_commands.describe(number="The match number")
    @requires(Access.MOD)
    async def cancel(self, ctx: GuildContext, number: MatchNumber) -> None:
        await ctx.defer()

        match = await cancel_match(self.services, ctx.guild, number)
        await send_match(ctx, match)

    @match.command(name="undo", description="Reopen a finished match and take back its elo")
    @app_commands.describe(number="The match number")
    @requires(Access.MOD)
    async def undo(self, ctx: GuildContext, number: MatchNumber) -> None:
        await ctx.defer()

        match = await undo_match(self.services, ctx.guild, number)
        await send_match(ctx, match)

    @commands.hybrid_command(
        name="replace", aliases=["sub", "swap"], description="Swap a player in an ongoing match"
    )
    @app_commands.describe(old="Who's leaving", new="Who's taking over", number="The match number")
    @requires(Access.MOD)
    async def replace(
        self, ctx: GuildContext, old: discord.User, new: discord.Member, number: MatchNumber
    ) -> None:
        await ctx.defer()

        match = await replace_player(
            self.services, ctx.guild, number, leaving_id=old.id, joining_id=new.id
        )
        await send_match(ctx, match)

    @commands.hybrid_command(
        name="rollback", aliases=["rb"], description="Undo every match a cheater won"
    )
    @app_commands.describe(user="The cheater, who can have left the server")
    @requires(Access.ADMIN)
    async def rollback(self, ctx: GuildContext, user: discord.User) -> None:
        await ctx.defer()

        numbers = await rollback_player(self.services, ctx.guild, user.id)
        await ctx.send(embed=success_embed(rollback_text(user, numbers)))

    @commands.hybrid_command(name="lastmatch", aliases=["lm"], description="Show the latest match")
    @requires(Access.PLAYER)
    async def lastmatch(self, ctx: GuildContext) -> None:
        matches = await self.services.matches.recent(ctx.guild.id, 1)

        if not matches:
            raise AthenaError(NO_MATCHES)

        await ctx.send(embed=match_embed(matches[0]))

    @commands.hybrid_command(name="recent", description="List the latest matches")
    @app_commands.describe(amount="How many matches to list")
    @requires(Access.PLAYER)
    async def recent(
        self,
        ctx: GuildContext,
        amount: commands.Range[int, 1, MAX_RECENT_MATCHES] = DEFAULT_RECENT_MATCHES,
    ) -> None:
        matches = await self.services.matches.recent(ctx.guild.id, amount)
        await ctx.send(embed=recent_matches_embed(matches))


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(MatchCog(bot))
