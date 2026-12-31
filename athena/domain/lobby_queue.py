"""One lobby's queue, from the first join to two full teams and a map."""

import random
from dataclasses import dataclass, field

from athena.domain.enums import QueuePhase, TeamColour
from athena.domain.names import mention, search_name
from athena.errors import AthenaError

NOT_QUEUEING = "The queue's locked while the match is being set up."
NOT_PICKING_TEAMS = "It's not time to pick players."
NOT_PICKING_MAP = "It's not time to pick a map."
NOT_YOUR_PICK = "It's not your turn to pick."
NOT_BLUE_CAPTAIN = "Only the blue captain picks the map."
PLAYER_NOT_AVAILABLE = "That player isn't up for picking."
MAP_NOT_IN_POOL = "That map isn't in the map pool."


@dataclass(frozen=True)
class QueueRules:
    """The lobby settings that decide how a full queue turns into a match."""

    size: int
    pick_teams: bool
    pick_map: bool
    maps: tuple[str, ...] = ()


@dataclass
class LobbyQueue:
    """The first member of each team is its captain."""

    phase: QueuePhase = QueuePhase.QUEUEING
    waiting: list[int] = field(default_factory=list)
    blue: list[int] = field(default_factory=list)
    orange: list[int] = field(default_factory=list)
    map_name: str | None = None
    rules: QueueRules | None = None

    @property
    def everyone(self) -> list[int]:
        return [*self.blue, *self.orange, *self.waiting]

    @property
    def is_queueing(self) -> bool:
        return self.phase is QueuePhase.QUEUEING

    @property
    def picking_team(self) -> TeamColour:
        """The smaller team picks next. Blue goes first."""
        if len(self.blue) <= len(self.orange):
            return TeamColour.BLUE

        return TeamColour.ORANGE

    @property
    def picking_captain(self) -> int:
        return self._team(self.picking_team)[0]

    def join(self, user_ids: list[int], rules: QueueRules) -> None:
        """Add a player, or a whole party at once. A full queue starts the match."""
        if not self.is_queueing:
            raise AthenaError(NOT_QUEUEING)

        for user_id in user_ids:
            if user_id in self.waiting:
                raise AthenaError(f"{mention(user_id)} is already in the queue.")

        spots_left = rules.size - len(self.waiting)

        if len(user_ids) > spots_left:
            raise AthenaError(f"There's not enough room in the queue ({spots_left} left).")

        self.waiting.extend(user_ids)

        if len(self.waiting) == rules.size:
            self._start(rules)

    def leave(self, user_id: int) -> None:
        if not self.is_queueing:
            raise AthenaError(NOT_QUEUEING)

        if user_id not in self.waiting:
            raise AthenaError(f"{mention(user_id)} isn't in the queue.")

        self.waiting.remove(user_id)

    def drop(self, user_id: int) -> bool:
        """Remove someone who can't play anymore, such as a banned player.

        If teams were already being made, everyone else goes back to waiting.
        """
        if user_id not in self.everyone:
            return False

        remaining = [member for member in self.everyone if member != user_id]
        self.clear()
        self.waiting = remaining
        return True

    def clear(self) -> None:
        self.phase = QueuePhase.QUEUEING
        self.waiting = []
        self.blue = []
        self.orange = []
        self.map_name = None
        self.rules = None

    def pick_player(self, captain_id: int, user_id: int) -> None:
        if self.phase is not QueuePhase.PICKING_TEAMS:
            raise AthenaError(NOT_PICKING_TEAMS)

        if captain_id != self.picking_captain:
            raise AthenaError(NOT_YOUR_PICK)

        if user_id not in self.waiting:
            raise AthenaError(PLAYER_NOT_AVAILABLE)

        self._move_to_team(user_id, self.picking_team)

        if len(self.waiting) == 1:
            self._move_to_team(self.waiting[0], self.picking_team)
            self._begin_map_phase()

    def pick_map(self, captain_id: int, map_name: str) -> None:
        if self.phase is not QueuePhase.PICKING_MAP or self.rules is None:
            raise AthenaError(NOT_PICKING_MAP)

        if captain_id != self.blue[0]:
            raise AthenaError(NOT_BLUE_CAPTAIN)

        chosen = search_name(map_name, list(self.rules.maps))

        if chosen is None:
            raise AthenaError(MAP_NOT_IN_POOL)

        self.map_name = chosen
        self.phase = QueuePhase.READY

    def _start(self, rules: QueueRules) -> None:
        """Freeze the rules, so changing a setting mid-pick can't break the match."""
        self.rules = rules
        random.shuffle(self.waiting)

        self._move_to_team(self.waiting[0], TeamColour.BLUE)
        self._move_to_team(self.waiting[0], TeamColour.ORANGE)

        if rules.pick_teams:
            self.phase = QueuePhase.PICKING_TEAMS
            return

        while self.waiting:
            self._move_to_team(self.waiting[0], self.picking_team)

        self._begin_map_phase()

    def _begin_map_phase(self) -> None:
        maps = self.rules.maps if self.rules is not None else ()

        if maps and self.rules is not None and self.rules.pick_map:
            self.phase = QueuePhase.PICKING_MAP
            return

        if maps:
            self.map_name = random.choice(maps)

        self.phase = QueuePhase.READY

    def _team(self, colour: TeamColour) -> list[int]:
        if colour is TeamColour.BLUE:
            return self.blue

        return self.orange

    def _move_to_team(self, user_id: int, colour: TeamColour) -> None:
        self.waiting.remove(user_id)
        self._team(colour).append(user_id)
