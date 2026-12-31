"""Shortcuts for setting up a server, its players and its matches."""

import asyncio
from collections.abc import Coroutine, Iterable
from typing import Any

from athena.database.models import Lobby, Match
from athena.domain.enums import TeamColour
from athena.errors import AthenaError
from athena.services.container import Services
from athena.services.lobbies import LobbyNumbers

GUILD = 1
OTHER_GUILD = 2
LOBBY = 100
OTHER_LOBBY = 200
MISSING = 999

WIN_ELO = 5
LOSS_ELO = 2

BLUE = [1, 2]
ORANGE = [3, 4]
EVERYONE = [*BLUE, *ORANGE]


async def register(services: Services, user_ids: Iterable[int], guild_id: int = GUILD) -> None:
    for user_id in user_ids:
        await services.players.register(guild_id, user_id, f"Player {user_id}")


async def create_lobby(
    services: Services,
    lobby_id: int = LOBBY,
    guild_id: int = GUILD,
    *,
    queue_size: int = 4,
    party_size: int = 1,
) -> Lobby:
    await services.lobbies.create(guild_id, lobby_id)

    return await services.lobbies.update_numbers(
        guild_id, lobby_id, LobbyNumbers(queue_size, party_size, WIN_ELO, LOSS_ELO)
    )


async def create_match(
    services: Services, *, blue: list[int] = BLUE, orange: list[int] = ORANGE
) -> Match:
    lobby = await services.lobbies.get(GUILD, LOBBY)
    return await services.matches.create(lobby, blue=blue, orange=orange, map_name=None)


async def report_new_match(
    services: Services,
    winner: TeamColour = TeamColour.BLUE,
    *,
    blue: list[int] = BLUE,
    orange: list[int] = ORANGE,
) -> Match:
    match = await create_match(services, blue=blue, orange=orange)
    return (await services.matches.report(GUILD, match.number, winner)).match


async def get_elos(services: Services, user_ids: Iterable[int]) -> list[int]:
    return [(await services.players.get(GUILD, user_id)).elo for user_id in user_ids]


async def get_record(services: Services, user_id: int) -> tuple[int, int, int]:
    """Someone's elo, wins and losses."""
    player = await services.players.get(GUILD, user_id)
    return player.elo, player.wins, player.losses


async def run_together(*calls: Coroutine[Any, Any, Any]) -> tuple[list[Any], list[AthenaError]]:
    """Run calls at the same time. Returns what worked, and what was refused.

    Anything that isn't an AthenaError, such as a deadlock, fails the test.
    """
    outcomes = await asyncio.gather(*calls, return_exceptions=True)
    worked = []
    refused = []

    for outcome in outcomes:
        if isinstance(outcome, AthenaError):
            refused.append(outcome)
        elif isinstance(outcome, BaseException):
            raise outcome
        else:
            worked.append(outcome)

    return worked, refused
