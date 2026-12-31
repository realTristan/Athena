"""Stats, the leaderboard, and changing stats by hand."""

from collections.abc import Sequence

import discord
from discord import app_commands
from discord.ext import commands

from athena.access import requires
from athena.actions.members import sync_players
from athena.bot import AthenaBot
from athena.constants import MAX_ELO, MAX_MATCHES_PLAYED, MAX_QUEUE_SIZE
from athena.context import GuildContext
from athena.database.models import Player
from athena.domain.enums import Access
from athena.domain.names import mention
from athena.errors import AthenaError
from athena.services.players import Stat
from athena.ui.embeds import success_embed
from athena.ui.player_embeds import leaderboard_embed, stats_embed
from athena.ui.usage import send_group_usage

USERS_USAGE = "<users...>"
NO_PLAYERS_PICKED = "Mention at least one player."
TOO_MANY_PLAYERS = f"You can only do {MAX_QUEUE_SIZE} players at once."


def unique_ids(members: Sequence[discord.Member]) -> list[int]:
    """The ids to change, without counting anyone twice."""
    user_ids = list(dict.fromkeys(member.id for member in members))

    if not user_ids:
        raise AthenaError(NO_PLAYERS_PICKED)

    if len(user_ids) > MAX_QUEUE_SIZE:
        raise AthenaError(TOO_MANY_PLAYERS)

    return user_ids


def new_elo_lines(players: Sequence[Player]) -> str:
    return "\n".join(
        f"{mention(player.user_id)} is now on **{player.elo:,}** elo." for player in players
    )


class StatsCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.services = bot.services

    @commands.hybrid_command(description="Show your stats, or someone else's")
    @app_commands.describe(user="Whose stats to show. Leave it out for your own")
    @requires(Access.PLAYER)
    async def stats(self, ctx: GuildContext, user: discord.Member | None = None) -> None:
        member = user or ctx.author
        player = await self.services.players.get(ctx.guild.id, member.id)

        await ctx.send(embed=stats_embed(player, member.display_avatar.url))

    @commands.hybrid_command(aliases=["lb"], description="Show the players with the most elo")
    @requires(Access.PLAYER)
    async def leaderboard(self, ctx: GuildContext) -> None:
        players = await self.services.players.leaderboard(ctx.guild.id)

        await ctx.send(embed=leaderboard_embed(players, ctx.guild.name))

    # Without `ignore_extra=False`, `=win @one typo @two` would quietly skip the second player.
    @commands.hybrid_command(
        usage=USERS_USAGE, ignore_extra=False, description="Give players a win in this lobby"
    )
    @app_commands.describe(users="Mention everyone who won")
    @requires(Access.MOD)
    async def win(self, ctx: GuildContext, users: commands.Greedy[discord.Member]) -> None:
        user_ids = unique_ids(users)
        await ctx.defer()

        players = await self.services.players.add_wins(ctx.guild.id, ctx.channel.id, user_ids)
        await self._sync_and_reply(ctx, players, new_elo_lines(players))

    @commands.hybrid_command(
        usage=USERS_USAGE, ignore_extra=False, description="Give players a loss in this lobby"
    )
    @app_commands.describe(users="Mention everyone who lost")
    @requires(Access.MOD)
    async def lose(self, ctx: GuildContext, users: commands.Greedy[discord.Member]) -> None:
        user_ids = unique_ids(users)
        await ctx.defer()

        players = await self.services.players.add_losses(ctx.guild.id, ctx.channel.id, user_ids)
        await self._sync_and_reply(ctx, players, new_elo_lines(players))

    @commands.hybrid_group(
        name="set", invoke_without_command=True, description="Change a player's stats"
    )
    @requires(Access.ADMIN)
    async def set_stats(self, ctx: GuildContext) -> None:
        await send_group_usage(ctx)

    @set_stats.command(name="elo", aliases=["points"], description="Set a player's elo")
    @app_commands.describe(user="Whose elo to set", amount="Their new elo")
    @requires(Access.ADMIN)
    async def set_elo(
        self,
        ctx: GuildContext,
        user: discord.Member,
        amount: commands.Range[int, -MAX_ELO, MAX_ELO],
    ) -> None:
        await self._set_stat(ctx, user, Stat.ELO, amount)

    @set_stats.command(name="wins", aliases=["win"], description="Set a player's wins")
    @app_commands.describe(user="Whose wins to set", amount="Their new number of wins")
    @requires(Access.ADMIN)
    async def set_wins(
        self,
        ctx: GuildContext,
        user: discord.Member,
        amount: commands.Range[int, 0, MAX_MATCHES_PLAYED],
    ) -> None:
        await self._set_stat(ctx, user, Stat.WINS, amount)

    @set_stats.command(name="losses", aliases=["lose", "loss"], description="Set a player's losses")
    @app_commands.describe(user="Whose losses to set", amount="Their new number of losses")
    @requires(Access.ADMIN)
    async def set_losses(
        self,
        ctx: GuildContext,
        user: discord.Member,
        amount: commands.Range[int, 0, MAX_MATCHES_PLAYED],
    ) -> None:
        await self._set_stat(ctx, user, Stat.LOSSES, amount)

    @commands.hybrid_group(
        fallback="player", invoke_without_command=True, description="Reset a player's stats"
    )
    @app_commands.describe(user="Whose stats to reset")
    @requires(Access.ADMIN)
    async def reset(self, ctx: GuildContext, user: discord.Member) -> None:
        await ctx.defer()

        player = await self.services.players.reset(ctx.guild.id, user.id)
        await self._sync_and_reply(ctx, [player], f"{user.mention}'s stats are back to zero.")

    @reset.command(name="all", description="Reset everyone's stats")
    @requires(Access.ADMIN)
    async def reset_all(self, ctx: GuildContext) -> None:
        await ctx.defer()
        players = await self.services.players.reset_all(ctx.guild.id)

        # Reply first. In a big server the nicknames take longer than a slash command can wait.
        message = "Everyone's stats are back to zero. Nicknames and roles can take a while."
        await ctx.send(embed=success_embed(message))
        await sync_players(self.services, ctx.guild, players)

    async def _set_stat(
        self, ctx: GuildContext, member: discord.Member, stat: Stat, amount: int
    ) -> None:
        await ctx.defer()
        player = await self.services.players.set_stat(ctx.guild.id, member.id, stat, amount)

        message = f"Set {member.mention}'s {stat.value} to **{amount:,}**."
        await self._sync_and_reply(ctx, [player], message)

    async def _sync_and_reply(
        self, ctx: GuildContext, players: Sequence[Player], message: str
    ) -> None:
        await sync_players(self.services, ctx.guild, players)
        await ctx.send(embed=success_embed(message))


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(StatsCog(bot))
