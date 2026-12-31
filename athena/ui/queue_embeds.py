"""What a queue looks like, from the first join to picking a map."""

import discord

from athena.constants import DEFAULT_PREFIX
from athena.domain.enums import QueuePhase, TeamColour
from athena.domain.lobby_queue import LobbyQueue
from athena.domain.names import mention
from athena.services.queues import QueueUpdate
from athena.ui.embeds import info_embed

NOBODY = "Nobody yet"
CAPTAIN_MARK = "(captain)"


def player_list(user_ids: list[int]) -> str:
    return "\n".join(mention(user_id) for user_id in user_ids) or NOBODY


def team_text(user_ids: list[int]) -> str:
    """A team's players. The first one is the captain."""
    captain, *others = user_ids
    lines = [f"{mention(captain)} {CAPTAIN_MARK}"]
    lines.extend(mention(user_id) for user_id in others)

    return "\n".join(lines)


def add_teams(embed: discord.Embed, *, blue: list[int], orange: list[int]) -> None:
    embed.add_field(name=f"{TeamColour.BLUE.label} team", value=team_text(blue))
    embed.add_field(name=f"{TeamColour.ORANGE.label} team", value=team_text(orange))


def queueing_embed(queue: LobbyQueue, size: int) -> discord.Embed:
    title = f"Queue [{len(queue.waiting)}/{size}]"
    return info_embed(player_list(queue.waiting), title=title)


def picking_teams_embed(queue: LobbyQueue, prefix: str) -> discord.Embed:
    description = (
        f"{mention(queue.picking_captain)}, it's your turn to pick for the "
        f"{queue.picking_team} team. Use `{prefix}pick @user`."
    )

    embed = info_embed(description, title="Picking teams")
    add_teams(embed, blue=queue.blue, orange=queue.orange)
    embed.add_field(name="Available players", value=player_list(queue.waiting), inline=False)
    return embed


def picking_map_embed(queue: LobbyQueue, prefix: str) -> discord.Embed:
    maps = queue.rules.maps if queue.rules is not None else ()
    map_lines = "\n".join(discord.utils.escape_markdown(name) for name in maps)
    description = (
        f"{mention(queue.blue[0])}, the blue captain picks the map. "
        f"Use `{prefix}pickmap name`.\n\n"
        f"**Maps**\n{map_lines}"
    )

    embed = info_embed(description, title="Picking a map")
    add_teams(embed, blue=queue.blue, orange=queue.orange)
    return embed


def queue_embed(update: QueueUpdate, prefix: str = DEFAULT_PREFIX) -> discord.Embed:
    """Show a queue that hasn't become a match yet."""
    if update.queue.phase is QueuePhase.PICKING_TEAMS:
        return picking_teams_embed(update.queue, prefix)

    if update.queue.phase is QueuePhase.PICKING_MAP:
        return picking_map_embed(update.queue, prefix)

    return queueing_embed(update.queue, update.lobby.queue_size)
