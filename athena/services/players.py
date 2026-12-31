"""Registration, stats and the leaderboard."""

from collections.abc import Iterable
from enum import StrEnum

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from athena.constants import LEADERBOARD_SIZE, MAX_ELO, MAX_MATCHES_PLAYED
from athena.database.connection import Database
from athena.database.models import Match, MatchPlayer, Player
from athena.domain.elo import loss_change
from athena.domain.names import clean_player_name, mention
from athena.errors import AthenaError
from athena.services.lobbies import get_lobby


class Stat(StrEnum):
    ELO = "elo"
    WINS = "wins"
    LOSSES = "losses"


def not_registered(user_id: int) -> AthenaError:
    return AthenaError(f"{mention(user_id)} isn't registered.")


async def find_players(
    session: AsyncSession, guild_id: int, user_ids: Iterable[int]
) -> dict[int, Player]:
    """The players who are registered, by user id."""
    query = select(Player).where(Player.guild_id == guild_id, Player.user_id.in_(list(user_ids)))

    return {player.user_id: player for player in await session.scalars(query)}


async def find_registered(
    session: AsyncSession, guild_id: int, user_ids: Iterable[int]
) -> list[Player]:
    """Like `find_players`, but everyone has to be registered."""
    wanted = list(dict.fromkeys(user_ids))
    players = await find_players(session, guild_id, wanted)

    for user_id in wanted:
        if user_id not in players:
            raise not_registered(user_id)

    return [players[user_id] for user_id in wanted]


async def forget_results(session: AsyncSession, guild_id: int, user_id: int | None = None) -> None:
    """Cut old matches loose from someone's stats, or everyone's, before those start over.

    Undoing one of those matches later would otherwise change stats it never counted towards.
    """
    guild_matches = select(Match.id).where(Match.guild_id == guild_id)
    query = (
        update(MatchPlayer).where(MatchPlayer.match_id.in_(guild_matches)).values(elo_change=None)
    )

    if user_id is not None:
        query = query.where(MatchPlayer.user_id == user_id)

    await session.execute(query)


def check_stat(stat: Stat, amount: int) -> None:
    lowest = -MAX_ELO if stat is Stat.ELO else 0
    highest = MAX_ELO if stat is Stat.ELO else MAX_MATCHES_PLAYED

    if not lowest <= amount <= highest:
        raise AthenaError(f"That has to be from {lowest:,} to {highest:,}.")


class PlayerService:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def find(self, guild_id: int, user_id: int) -> Player | None:
        async with self._database.transaction() as session:
            return await session.get(Player, (guild_id, user_id))

    async def user_ids(self, guild_id: int) -> list[int]:
        """Everyone who's registered."""
        query = select(Player.user_id).where(Player.guild_id == guild_id)

        async with self._database.transaction() as session:
            return list(await session.scalars(query))

    async def get(self, guild_id: int, user_id: int) -> Player:
        player = await self.find(guild_id, user_id)

        if player is None:
            raise not_registered(user_id)

        return player

    async def register(self, guild_id: int, user_id: int, name: str) -> Player:
        player_name = clean_player_name(name)

        async with self._database.guild_transaction(guild_id) as session:
            if await session.get(Player, (guild_id, user_id)) is not None:
                raise AthenaError(f"{mention(user_id)} is already registered.")

            player = Player(guild_id=guild_id, user_id=user_id, name=player_name)
            session.add(player)

        return player

    async def unregister(self, guild_id: int, user_id: int) -> None:
        async with self._database.guild_transaction(guild_id) as session:
            [player] = await find_registered(session, guild_id, [user_id])
            await session.delete(player)
            await forget_results(session, guild_id, user_id)

    async def rename(self, guild_id: int, user_id: int, name: str) -> Player:
        player_name = clean_player_name(name)

        async with self._database.guild_transaction(guild_id) as session:
            [player] = await find_registered(session, guild_id, [user_id])
            player.name = player_name

        return player

    async def set_stat(self, guild_id: int, user_id: int, stat: Stat, amount: int) -> Player:
        check_stat(stat, amount)

        async with self._database.guild_transaction(guild_id) as session:
            [player] = await find_registered(session, guild_id, [user_id])
            setattr(player, stat.value, amount)

        return player

    async def add_wins(self, guild_id: int, channel_id: int, user_ids: list[int]) -> list[Player]:
        """Give each player a win, using the lobby's elo settings."""
        async with self._database.guild_transaction(guild_id) as session:
            lobby = await get_lobby(session, guild_id, channel_id)
            players = await find_registered(session, guild_id, user_ids)

            for player in players:
                player.elo += lobby.win_elo
                player.wins += 1

        return players

    async def add_losses(self, guild_id: int, channel_id: int, user_ids: list[int]) -> list[Player]:
        """Give each player a loss, using the lobby's elo settings."""
        async with self._database.guild_transaction(guild_id) as session:
            lobby = await get_lobby(session, guild_id, channel_id)
            players = await find_registered(session, guild_id, user_ids)

            for player in players:
                player.elo += loss_change(
                    player.elo, lobby.loss_elo, allow_negative=lobby.negative_elo
                )
                player.losses += 1

        return players

    async def reset(self, guild_id: int, user_id: int) -> Player:
        async with self._database.guild_transaction(guild_id) as session:
            [player] = await find_registered(session, guild_id, [user_id])
            player.elo = 0
            player.wins = 0
            player.losses = 0
            await forget_results(session, guild_id, user_id)

        return player

    async def reset_all(self, guild_id: int) -> list[Player]:
        """Reset everyone, and return them so their roles and nicknames can be updated."""
        reset_query = (
            update(Player).where(Player.guild_id == guild_id).values(elo=0, wins=0, losses=0)
        )
        players_query = select(Player).where(Player.guild_id == guild_id)

        async with self._database.guild_transaction(guild_id) as session:
            await session.execute(reset_query)
            await forget_results(session, guild_id)
            return list(await session.scalars(players_query))

    async def leaderboard(self, guild_id: int) -> list[Player]:
        query = (
            select(Player)
            .where(Player.guild_id == guild_id)
            .order_by(Player.elo.desc(), Player.wins.desc(), Player.user_id)
            .limit(LEADERBOARD_SIZE)
        )

        async with self._database.transaction() as session:
            return list(await session.scalars(query))
