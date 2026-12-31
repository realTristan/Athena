"""What a match looks like, and the list of recent ones."""

from collections.abc import Sequence

import discord

from athena.database.models import Match
from athena.domain.enums import MatchStatus, TeamColour
from athena.ui.embeds import SEPARATOR, Colour, info_embed
from athena.ui.queue_embeds import add_teams

NO_MAP = "None"
NO_WINNER = "None"
NO_MATCHES = "There haven't been any matches yet."

STATUS_COLOURS = {
    MatchStatus.ONGOING: Colour.INFO,
    MatchStatus.REPORTED: Colour.SUCCESS,
    MatchStatus.CANCELLED: Colour.ERROR,
    MatchStatus.ROLLED_BACK: Colour.ERROR,
}


def map_text(match: Match) -> str:
    if match.map_name is None:
        return NO_MAP

    return discord.utils.escape_markdown(match.map_name)


def winner_text(match: Match) -> str:
    if match.winner is None:
        return NO_WINNER

    return match.winner.label


def match_embed(match: Match) -> discord.Embed:
    embed = discord.Embed(title=f"Match #{match.number}", colour=STATUS_COLOURS[match.status])
    embed.add_field(name="Status", value=match.status.label)
    embed.add_field(name="Map", value=map_text(match))
    embed.add_field(name="Winner", value=winner_text(match))

    add_teams(embed, blue=match.team(TeamColour.BLUE), orange=match.team(TeamColour.ORANGE))
    return embed


def match_line(match: Match) -> str:
    parts = (
        f"**#{match.number}**",
        match.status.label,
        f"Map: {map_text(match)}",
        f"Winner: {winner_text(match)}",
    )

    return SEPARATOR.join(parts)


def recent_matches_embed(matches: Sequence[Match]) -> discord.Embed:
    description = "\n".join(match_line(match) for match in matches) or NO_MATCHES
    return info_embed(description, title="Recent matches")
