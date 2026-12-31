"""Parties for one server, kept in memory."""

from dataclasses import dataclass, field

from athena.constants import MIN_PARTY_SIZE
from athena.errors import AthenaError

ALREADY_IN_PARTY = "You're already in a party."
NOT_IN_PARTY = "You're not in a party."
NOT_PARTY_LEADER = "You're not a party leader. Make a party first."
PLAYER_ALREADY_IN_PARTY = "That player's already in a party."
PLAYER_NOT_IN_PARTY = "That player isn't in your party."
CANNOT_KICK_YOURSELF = "You can't kick yourself. Leave the party instead."
PARTIES_ARE_OFF = "Parties are off in this lobby. An admin can turn them on in `lobby settings`."
CANNOT_INVITE_YOURSELF = "You can't invite yourself."


@dataclass
class Party:
    """The leader is always the first member."""

    members: list[int]

    @property
    def leader(self) -> int:
        return self.members[0]

    @property
    def size(self) -> int:
        return len(self.members)


@dataclass
class PartyBook:
    parties: list[Party] = field(default_factory=list)

    def find(self, user_id: int) -> Party | None:
        """Find the party someone is in, as leader or member."""
        for party in self.parties:
            if user_id in party.members:
                return party

        return None

    def create(self, leader_id: int) -> Party:
        if self.find(leader_id) is not None:
            raise AthenaError(ALREADY_IN_PARTY)

        party = Party(members=[leader_id])
        self.parties.append(party)
        return party

    def led_by(self, leader_id: int) -> Party:
        party = self.find(leader_id)

        if party is None or party.leader != leader_id:
            raise AthenaError(NOT_PARTY_LEADER)

        return party

    def check_can_add(self, leader_id: int, user_id: int, max_size: int) -> Party:
        """Check that an invite would work, both when it's sent and when it's accepted."""
        if leader_id == user_id:
            raise AthenaError(CANNOT_INVITE_YOURSELF)

        party = self.led_by(leader_id)

        if self.find(user_id) is not None:
            raise AthenaError(PLAYER_ALREADY_IN_PARTY)

        if max_size == MIN_PARTY_SIZE:
            raise AthenaError(PARTIES_ARE_OFF)

        if party.size >= max_size:
            raise AthenaError(f"The party's full ({party.size}/{max_size}).")

        return party

    def add(self, leader_id: int, user_id: int, max_size: int) -> Party:
        party = self.check_can_add(leader_id, user_id, max_size)
        party.members.append(user_id)
        return party

    def leave(self, user_id: int) -> bool:
        """Leave a party. Returns True if that disbanded it, which happens when the leader goes."""
        party = self.find(user_id)

        if party is None:
            raise AthenaError(NOT_IN_PARTY)

        if party.leader == user_id:
            self.parties.remove(party)
            return True

        party.members.remove(user_id)
        return False

    def kick(self, leader_id: int, user_id: int) -> Party:
        party = self.led_by(leader_id)

        if leader_id == user_id:
            raise AthenaError(CANNOT_KICK_YOURSELF)

        if user_id not in party.members:
            raise AthenaError(PLAYER_NOT_IN_PARTY)

        party.members.remove(user_id)
        return party
