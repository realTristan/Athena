"""Joining, leaving and picking. A finished queue becomes a match."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from copy import deepcopy
from dataclasses import dataclass

from athena.database.connection import Database
from athena.database.models import Lobby, Match, Player
from athena.domain.enums import QueuePhase
from athena.domain.lobby_queue import LobbyQueue, QueueRules
from athena.domain.names import channel_mention, mention, relative_time
from athena.errors import AthenaError
from athena.services.bans import find_active_ban
from athena.services.live_state import GuildState, LiveState
from athena.services.lobbies import LobbyService
from athena.services.matches import MatchService
from athena.services.players import not_registered

NOT_PARTY_LEADER = "Only your party leader can join the queue."


@dataclass
class QueueUpdate:
    """What a queue looks like after a change. `match` is set if that change started one."""

    lobby: Lobby
    queue: LobbyQueue
    match: Match | None = None


def rules_for(lobby: Lobby) -> QueueRules:
    return QueueRules(
        size=lobby.queue_size,
        pick_teams=lobby.pick_teams,
        pick_map=lobby.pick_map,
        maps=tuple(lobby.map_names),
    )


def group_joining_with(state: GuildState, user_id: int, max_party_size: int) -> list[int]:
    """The players who queue together: a whole party, or just one person."""
    party = state.parties.find(user_id)

    if party is None:
        return [user_id]

    if party.leader != user_id:
        raise AthenaError(NOT_PARTY_LEADER)

    if party.size > max_party_size:
        raise AthenaError(f"This lobby only takes parties of up to {max_party_size}.")

    return list(party.members)


class QueueService:
    def __init__(
        self, database: Database, live: LiveState, lobbies: LobbyService, matches: MatchService
    ) -> None:
        self._database = database
        self._live = live
        self._lobbies = lobbies
        self._matches = matches

    async def show(self, guild_id: int, lobby_id: int) -> QueueUpdate:
        lobby = await self._lobbies.get(guild_id, lobby_id)
        queue = self._live.guild(guild_id).queue(lobby_id)

        return QueueUpdate(lobby, deepcopy(queue))

    async def join(self, guild_id: int, lobby_id: int, user_id: int) -> QueueUpdate:
        """Queue a player, along with their party if they lead one."""
        state = self._live.guild(guild_id)

        async with self._change(guild_id, lobby_id) as update:
            user_ids = group_joining_with(state, user_id, update.lobby.party_size)

            for member_id in user_ids:
                self._check_not_queued(state, member_id)
                await self._check_can_play(guild_id, member_id)

            update.queue.join(user_ids, rules_for(update.lobby))

        return update

    async def leave(self, guild_id: int, lobby_id: int, user_id: int) -> QueueUpdate:
        async with self._change(guild_id, lobby_id) as update:
            update.queue.leave(user_id)

        return update

    async def clear(self, guild_id: int, lobby_id: int) -> QueueUpdate:
        async with self._change(guild_id, lobby_id) as update:
            update.queue.clear()

        return update

    async def pick_player(
        self, guild_id: int, lobby_id: int, *, captain_id: int, user_id: int
    ) -> QueueUpdate:
        async with self._change(guild_id, lobby_id) as update:
            update.queue.pick_player(captain_id, user_id)

        return update

    async def pick_map(
        self, guild_id: int, lobby_id: int, *, captain_id: int, map_name: str
    ) -> QueueUpdate:
        async with self._change(guild_id, lobby_id) as update:
            update.queue.pick_map(captain_id, map_name)

        return update

    async def drop_player(self, guild_id: int, user_id: int) -> None:
        """Take someone out of every queue, for example when they're banned or leave the server."""
        state = self._live.guild(guild_id)

        async with state.lock:
            for queue in state.queues.values():
                queue.drop(user_id)

    @asynccontextmanager
    async def _change(self, guild_id: int, lobby_id: int) -> AsyncIterator[QueueUpdate]:
        """Change a copy of the queue, and only keep it if everything worked.

        If saving the match fails, the queue stays as it was and the last step can be tried again.
        """
        state = self._live.guild(guild_id)

        async with state.lock:
            lobby = await self._lobbies.get(guild_id, lobby_id)
            update = QueueUpdate(lobby, deepcopy(state.queue(lobby_id)))

            yield update

            if update.queue.phase is QueuePhase.READY:
                update.match = await self._matches.create(
                    lobby,
                    blue=update.queue.blue,
                    orange=update.queue.orange,
                    map_name=update.queue.map_name,
                )
                state.queues[lobby_id] = LobbyQueue()
            else:
                state.queues[lobby_id] = deepcopy(update.queue)

    def _check_not_queued(self, state: GuildState, user_id: int) -> None:
        queued_in = state.lobby_of(user_id)

        if queued_in is not None:
            lobby = channel_mention(queued_in)
            raise AthenaError(f"{mention(user_id)} is already queued in {lobby}.")

    async def _check_can_play(self, guild_id: int, user_id: int) -> None:
        async with self._database.transaction() as session:
            player = await session.get(Player, (guild_id, user_id))
            ban = await find_active_ban(session, guild_id, user_id)

        if player is None:
            raise not_registered(user_id)

        if ban is not None:
            raise AthenaError(
                f"{mention(user_id)} is banned from the queue. "
                f"The ban ends {relative_time(ban.expires_at)}. Reason: {ban.reason}"
            )
