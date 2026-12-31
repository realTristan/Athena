"""Lobbies and their map pools."""

from dataclasses import dataclass
from typing import TypedDict, Unpack

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from athena.constants import (
    MAX_ELO_PER_MATCH,
    MAX_LOBBIES_PER_GUILD,
    MAX_MAPS_PER_LOBBY,
    MAX_QUEUE_SIZE,
    MIN_PARTY_SIZE,
    MIN_QUEUE_SIZE,
)
from athena.database.connection import Database
from athena.database.models import Lobby, LobbyMap
from athena.domain.lobby_queue import MAP_NOT_IN_POOL
from athena.domain.names import clean_map_name, find_name
from athena.errors import AthenaError
from athena.services.live_state import LiveState

NOT_A_LOBBY = "This channel isn't a lobby."
ALREADY_A_LOBBY = "This channel's already a lobby."
QUEUE_NOT_EMPTY = "Clear the queue before you change its size."
MAP_ALREADY_ADDED = "That map's already in the map pool."
UNEVEN_QUEUE_SIZE = "Queue size has to be an even number, so the teams are fair."


@dataclass(frozen=True)
class LobbyNumbers:
    """The lobby settings that are typed in as numbers."""

    queue_size: int
    party_size: int
    win_elo: int
    loss_elo: int

    def check(self) -> None:
        if not MIN_QUEUE_SIZE <= self.queue_size <= MAX_QUEUE_SIZE:
            raise AthenaError(f"Queue size has to be from {MIN_QUEUE_SIZE} to {MAX_QUEUE_SIZE}.")

        if self.queue_size % 2 != 0:
            raise AthenaError(UNEVEN_QUEUE_SIZE)

        if not MIN_PARTY_SIZE <= self.party_size <= self.queue_size:
            raise AthenaError(f"Party size has to be from {MIN_PARTY_SIZE} to the queue size.")

        for amount in (self.win_elo, self.loss_elo):
            if not 0 <= amount <= MAX_ELO_PER_MATCH:
                raise AthenaError(f"Elo per match has to be from 0 to {MAX_ELO_PER_MATCH:,}.")


class LobbySwitches(TypedDict, total=False):
    negative_elo: bool
    pick_teams: bool
    pick_map: bool


async def get_lobby(session: AsyncSession, guild_id: int, channel_id: int) -> Lobby:
    lobby = await session.get(Lobby, channel_id)

    if lobby is None or lobby.guild_id != guild_id:
        raise AthenaError(NOT_A_LOBBY)

    return lobby


class LobbyService:
    def __init__(self, database: Database, live: LiveState) -> None:
        self._database = database
        self._live = live

    async def get(self, guild_id: int, channel_id: int) -> Lobby:
        async with self._database.transaction() as session:
            return await get_lobby(session, guild_id, channel_id)

    async def all(self, guild_id: int) -> list[Lobby]:
        query = select(Lobby).where(Lobby.guild_id == guild_id).order_by(Lobby.channel_id)

        async with self._database.transaction() as session:
            return list(await session.scalars(query))

    async def create(self, guild_id: int, channel_id: int) -> int:
        """Turn a channel into a lobby. Returns how many the server has now."""
        async with self._database.guild_transaction(guild_id) as session:
            if await session.get(Lobby, channel_id) is not None:
                raise AthenaError(ALREADY_A_LOBBY)

            count_query = select(func.count()).where(Lobby.guild_id == guild_id)
            lobby_count = await session.scalar(count_query) or 0

            if lobby_count >= MAX_LOBBIES_PER_GUILD:
                raise AthenaError(f"You can't have more than {MAX_LOBBIES_PER_GUILD} lobbies.")

            session.add(Lobby(guild_id=guild_id, channel_id=channel_id))

        return lobby_count + 1

    async def delete(self, guild_id: int, channel_id: int) -> None:
        state = self._live.guild(guild_id)

        async with state.lock:
            async with self._database.guild_transaction(guild_id) as session:
                lobby = await get_lobby(session, guild_id, channel_id)
                await session.delete(lobby)

            state.queues.pop(channel_id, None)

    async def update_numbers(self, guild_id: int, channel_id: int, numbers: LobbyNumbers) -> Lobby:
        numbers.check()
        state = self._live.guild(guild_id)

        async with state.lock, self._database.guild_transaction(guild_id) as session:
            lobby = await get_lobby(session, guild_id, channel_id)

            if numbers.queue_size != lobby.queue_size and state.queue(channel_id).everyone:
                raise AthenaError(QUEUE_NOT_EMPTY)

            lobby.queue_size = numbers.queue_size
            lobby.party_size = numbers.party_size
            lobby.win_elo = numbers.win_elo
            lobby.loss_elo = numbers.loss_elo

        return lobby

    async def update_switches(
        self, guild_id: int, channel_id: int, **changes: Unpack[LobbySwitches]
    ) -> Lobby:
        async with self._database.guild_transaction(guild_id) as session:
            lobby = await get_lobby(session, guild_id, channel_id)

            for name, value in changes.items():
                setattr(lobby, name, value)

        return lobby

    async def add_map(self, guild_id: int, channel_id: int, name: str) -> str:
        map_name = clean_map_name(name)

        async with self._database.guild_transaction(guild_id) as session:
            lobby = await get_lobby(session, guild_id, channel_id)

            if find_name(map_name, lobby.map_names) is not None:
                raise AthenaError(MAP_ALREADY_ADDED)

            if len(lobby.maps) >= MAX_MAPS_PER_LOBBY:
                raise AthenaError(f"You can't have more than {MAX_MAPS_PER_LOBBY} maps.")

            lobby.maps.append(LobbyMap(name=map_name))

        return map_name

    async def remove_map(self, guild_id: int, channel_id: int, name: str) -> str:
        async with self._database.guild_transaction(guild_id) as session:
            lobby = await get_lobby(session, guild_id, channel_id)
            map_name = find_name(name, lobby.map_names)

            if map_name is None:
                raise AthenaError(MAP_NOT_IN_POOL)

            lobby.maps = [lobby_map for lobby_map in lobby.maps if lobby_map.name != map_name]

        return map_name
