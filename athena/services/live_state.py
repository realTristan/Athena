"""Queues and parties, kept in memory. A restart clears them."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field

from athena.domain.lobby_queue import LobbyQueue
from athena.domain.parties import PartyBook


@dataclass
class GuildState:
    """Hold `lock` for anything that checks and then changes a queue or a party."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    queues: dict[int, LobbyQueue] = field(default_factory=dict)
    parties: PartyBook = field(default_factory=PartyBook)

    def queue(self, lobby_id: int) -> LobbyQueue:
        return self.queues.setdefault(lobby_id, LobbyQueue())

    def lobby_of(self, user_id: int) -> int | None:
        """The lobby someone is queued in, if any."""
        for lobby_id, queue in self.queues.items():
            if user_id in queue.everyone:
                return lobby_id

        return None


class LiveState:
    def __init__(self) -> None:
        self._guilds: defaultdict[int, GuildState] = defaultdict(GuildState)

    def guild(self, guild_id: int) -> GuildState:
        return self._guilds[guild_id]
