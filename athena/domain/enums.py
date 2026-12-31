"""The fixed sets of values used by queues and matches."""

from enum import IntEnum, StrEnum


class TeamColour(StrEnum):
    BLUE = "blue"
    ORANGE = "orange"

    @property
    def label(self) -> str:
        return self.value.capitalize()


class MatchStatus(StrEnum):
    ONGOING = "ongoing"
    REPORTED = "reported"
    CANCELLED = "cancelled"
    ROLLED_BACK = "rolled_back"

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").capitalize()


class QueuePhase(StrEnum):
    QUEUEING = "queueing"
    PICKING_TEAMS = "picking_teams"
    PICKING_MAP = "picking_map"
    READY = "ready"


class Access(IntEnum):
    """Who can run a command. Higher levels include the lower ones."""

    PLAYER = 0
    MOD = 1
    ADMIN = 2
    SERVER_ADMIN = 3

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").capitalize()
