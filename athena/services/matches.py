"""Match history and results. Each change is one transaction, so elo can't be applied twice."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from athena.database.connection import Database
from athena.database.models import Lobby, Match, MatchPlayer, Player
from athena.domain.enums import MatchStatus, TeamColour
from athena.domain.names import mention
from athena.errors import AthenaError
from athena.services.guilds import lock_guild
from athena.services.match_results import apply_result, revert_results
from athena.services.players import lock_players, lock_registered

FIRST_MATCH_NUMBER = 1
UNDOABLE_STATUSES = (MatchStatus.REPORTED, MatchStatus.CANCELLED)


@dataclass(frozen=True)
class MatchResult:
    """A changed match, and the players whose elo changed with it."""

    match: Match
    players: Sequence[Player]


@dataclass(frozen=True)
class RollbackResult:
    match_numbers: Sequence[int]
    players: Sequence[Player]


def match_not_found(number: int) -> AthenaError:
    return AthenaError(f"There's no match #{number}.")


async def lock_match(session: AsyncSession, guild_id: int, number: int) -> Match:
    """Lock a match until commit, so two people can't change it at once."""
    query = (
        select(Match).where(Match.guild_id == guild_id, Match.number == number).with_for_update()
    )
    match = await session.scalar(query)

    if match is None:
        raise match_not_found(number)

    return match


def check_ongoing(match: Match) -> None:
    if match.status is not MatchStatus.ONGOING:
        raise AthenaError(f"Match #{match.number} is already {match.status.label.lower()}.")


def match_players(blue: Sequence[int], orange: Sequence[int]) -> list[MatchPlayer]:
    teams = {TeamColour.BLUE: blue, TeamColour.ORANGE: orange}

    return [
        MatchPlayer(user_id=user_id, team=colour, position=position)
        for colour, user_ids in teams.items()
        for position, user_id in enumerate(user_ids)
    ]


async def lock_match_players(session: AsyncSession, match: Match) -> dict[int, Player]:
    return await lock_players(session, match.guild_id, [spot.user_id for spot in match.players])


async def lock_reported_matches(
    session: AsyncSession, guild_id: int, user_id: int
) -> Sequence[Match]:
    """Lock the reported matches someone played in, oldest first.

    The ids are read first, because a locking join would also lock `match_players` rows, and
    that can deadlock with someone reporting one of the matches.
    """
    ids_query = (
        select(Match.id)
        .join(MatchPlayer, MatchPlayer.match_id == Match.id)
        .where(Match.guild_id == guild_id, MatchPlayer.user_id == user_id)
    )
    match_ids = list(await session.scalars(ids_query))

    matches_query = (
        select(Match)
        .where(Match.id.in_(match_ids), Match.status == MatchStatus.REPORTED)
        .order_by(Match.id)
        .with_for_update()
    )

    return (await session.scalars(matches_query)).all()


class MatchService:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def create(
        self, lobby: Lobby, *, blue: Sequence[int], orange: Sequence[int], map_name: str | None
    ) -> Match:
        async with self._database.transaction() as session:
            await lock_guild(session, lobby.guild_id)

            latest_query = select(func.max(Match.number)).where(Match.guild_id == lobby.guild_id)
            latest_number = await session.scalar(latest_query)
            number = FIRST_MATCH_NUMBER if latest_number is None else latest_number + 1

            match = Match(
                guild_id=lobby.guild_id,
                number=number,
                map_name=map_name,
                win_elo=lobby.win_elo,
                loss_elo=lobby.loss_elo,
                negative_elo=lobby.negative_elo,
                status=MatchStatus.ONGOING,
                players=match_players(blue, orange),
            )
            session.add(match)

        return match

    async def get(self, guild_id: int, number: int) -> Match:
        query = select(Match).where(Match.guild_id == guild_id, Match.number == number)

        async with self._database.transaction() as session:
            match = await session.scalar(query)

        if match is None:
            raise match_not_found(number)

        return match

    async def recent(self, guild_id: int, amount: int) -> list[Match]:
        """The latest matches, newest first."""
        query = (
            select(Match)
            .where(Match.guild_id == guild_id)
            .order_by(Match.number.desc())
            .limit(amount)
        )

        async with self._database.transaction() as session:
            return list(await session.scalars(query))

    async def set_category(self, match_id: int, category_id: int | None) -> None:
        async with self._database.transaction() as session:
            match = await session.get_one(Match, match_id)
            match.category_id = category_id

    async def report(self, guild_id: int, number: int, winner: TeamColour) -> MatchResult:
        async with self._database.transaction() as session:
            match = await lock_match(session, guild_id, number)
            check_ongoing(match)

            match.status = MatchStatus.REPORTED
            match.winner = winner

            players = await lock_match_players(session, match)
            apply_result(match, players)

        return MatchResult(match, list(players.values()))

    async def cancel(self, guild_id: int, number: int) -> Match:
        async with self._database.transaction() as session:
            match = await lock_match(session, guild_id, number)
            check_ongoing(match)
            match.status = MatchStatus.CANCELLED

        return match

    async def undo(self, guild_id: int, number: int) -> MatchResult:
        """Reopen a reported or cancelled match, and take back any elo it gave."""
        async with self._database.transaction() as session:
            match = await lock_match(session, guild_id, number)

            if match.status not in UNDOABLE_STATUSES:
                raise AthenaError(f"Match #{number} is {match.status.label.lower()}, not finished.")

            players: dict[int, Player] = {}

            if match.status is MatchStatus.REPORTED:
                players = await lock_match_players(session, match)
                revert_results([match], players)

            match.status = MatchStatus.ONGOING
            match.winner = None

        return MatchResult(match, list(players.values()))

    async def rollback(self, guild_id: int, user_id: int) -> RollbackResult:
        """Undo every match a cheater won. Matches they lost still count."""
        async with self._database.transaction() as session:
            reported = await lock_reported_matches(session, guild_id, user_id)
            matches = [match for match in reported if user_id in match.winning_team]
            user_ids = {spot.user_id for match in matches for spot in match.players}
            players = await lock_players(session, guild_id, user_ids)

            revert_results(matches, players)

            for match in matches:
                match.status = MatchStatus.ROLLED_BACK

        return RollbackResult([match.number for match in matches], list(players.values()))

    async def replace(
        self, guild_id: int, number: int, *, leaving_id: int, joining_id: int
    ) -> Match:
        """Swap a player in an ongoing match. A captain's sub becomes the captain."""
        async with self._database.transaction() as session:
            match = await lock_match(session, guild_id, number)
            check_ongoing(match)

            spots = {spot.user_id: spot for spot in match.players}

            if leaving_id not in spots:
                raise AthenaError(f"{mention(leaving_id)} isn't in match #{number}.")

            if joining_id in spots:
                raise AthenaError(f"{mention(joining_id)} is already in match #{number}.")

            await lock_registered(session, guild_id, [joining_id])
            spots[leaving_id].user_id = joining_id

        return match
