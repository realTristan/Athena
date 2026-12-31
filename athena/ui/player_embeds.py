"""Stats and the leaderboard."""

from collections.abc import Sequence

import discord
from discord.utils import escape_markdown

from athena.database.models import Player
from athena.domain.names import mention
from athena.ui.embeds import SEPARATOR, info_embed

NOBODY_REGISTERED = "Nobody's registered yet."


def stats_embed(player: Player, avatar_url: str) -> discord.Embed:
    lines = (
        f"**Elo:** {player.elo:,}",
        f"**Wins:** {player.wins:,}",
        f"**Losses:** {player.losses:,}",
        f"**Matches:** {player.matches_played:,}",
    )
    embed = info_embed("\n".join(lines))
    embed.set_author(name=player.name, icon_url=avatar_url)

    return embed


def leaderboard_embed(players: Sequence[Player], guild_name: str) -> discord.Embed:
    lines = [
        f"**{rank}.** {mention(player.user_id)} [**{player.elo:,}**]"
        for rank, player in enumerate(players, start=1)
    ]
    title = f"Leaderboard{SEPARATOR}{escape_markdown(guild_name)}"

    return info_embed("\n".join(lines) or NOBODY_REGISTERED, title=title)
