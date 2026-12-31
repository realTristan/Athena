"""Builds every service once, so the rest of the bot can share them."""

from dataclasses import dataclass

from athena.database.connection import Database
from athena.services.bans import BanService
from athena.services.guilds import GuildService
from athena.services.live_state import LiveState
from athena.services.lobbies import LobbyService
from athena.services.matches import MatchService
from athena.services.parties import PartyService
from athena.services.players import PlayerService
from athena.services.queues import QueueService


@dataclass(frozen=True)
class Services:
    guilds: GuildService
    lobbies: LobbyService
    players: PlayerService
    bans: BanService
    matches: MatchService
    queues: QueueService
    parties: PartyService


def build_services(database: Database) -> Services:
    live = LiveState()
    lobbies = LobbyService(database, live)
    matches = MatchService(database)

    return Services(
        guilds=GuildService(database),
        lobbies=lobbies,
        players=PlayerService(database),
        bans=BanService(database),
        matches=matches,
        queues=QueueService(database, live, lobbies, matches),
        parties=PartyService(live, lobbies),
    )
