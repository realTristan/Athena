"""Party commands, checked against the lobby they're used in."""

from athena.domain.names import mention
from athena.domain.parties import ALREADY_IN_PARTY, Party
from athena.errors import AthenaError
from athena.services.live_state import GuildState, LiveState
from athena.services.lobbies import LobbyService

PARTY_GONE = "That party doesn't exist anymore."


class PartyService:
    def __init__(self, live: LiveState, lobbies: LobbyService) -> None:
        self._live = live
        self._lobbies = lobbies

    async def create(self, guild_id: int, leader_id: int) -> Party:
        state = self._live.guild(guild_id)

        async with state.lock:
            return state.parties.create(leader_id)

    async def check_invite(
        self, guild_id: int, lobby_id: int, *, leader_id: int, user_id: int
    ) -> None:
        """Check an invite before it's sent. `accept_invite` checks it all again."""
        lobby = await self._lobbies.get(guild_id, lobby_id)
        self._live.guild(guild_id).parties.check_can_add(leader_id, user_id, lobby.party_size)

    async def accept_invite(
        self, guild_id: int, lobby_id: int, *, leader_id: int, user_id: int
    ) -> tuple[Party, int]:
        """Join a party. Returns the party and the most people it can have."""
        lobby = await self._lobbies.get(guild_id, lobby_id)
        state = self._live.guild(guild_id)

        async with state.lock:
            self._check_can_accept(state, leader_id, user_id)
            party = state.parties.add(leader_id, user_id, lobby.party_size)

        return party, lobby.party_size

    async def leave(self, guild_id: int, user_id: int) -> bool:
        """Leave a party. Returns True if that disbanded it."""
        state = self._live.guild(guild_id)

        async with state.lock:
            return state.parties.leave(user_id)

    async def kick(self, guild_id: int, *, leader_id: int, user_id: int) -> None:
        state = self._live.guild(guild_id)

        async with state.lock:
            state.parties.kick(leader_id, user_id)

    async def drop_player(self, guild_id: int, user_id: int) -> None:
        """Take someone out of their party, if they have one."""
        state = self._live.guild(guild_id)

        async with state.lock:
            if state.parties.find(user_id) is not None:
                state.parties.leave(user_id)

    def show(self, guild_id: int, user_id: int) -> Party:
        party = self._live.guild(guild_id).parties.find(user_id)

        if party is None:
            raise AthenaError(f"{mention(user_id)} isn't in a party.")

        return party

    def _check_can_accept(self, state: GuildState, leader_id: int, user_id: int) -> None:
        """The party book's own errors are worded for the leader, not the invited player."""
        party = state.parties.find(leader_id)

        if party is None or party.leader != leader_id:
            raise AthenaError(PARTY_GONE)

        if state.parties.find(user_id) is not None:
            raise AthenaError(ALREADY_IN_PARTY)
