import pytest

from athena.database.connection import Database
from athena.domain.enums import MatchStatus, TeamColour
from athena.errors import AthenaError
from athena.services.container import Services, build_services
from tests.services.helpers import (
    BLUE,
    EVERYONE,
    GUILD,
    LOBBY,
    LOSS_ELO,
    MISSING,
    ORANGE,
    OTHER_GUILD,
    WIN_ELO,
    create_lobby,
    create_match,
    get_elos,
    get_record,
    report_new_match,
    run_together,
)


async def test_teams_keep_their_order(ready: Services) -> None:
    created = await create_match(ready, blue=[4, 1], orange=[3, 2])
    match = await ready.matches.get(GUILD, created.number)

    assert match.team(TeamColour.BLUE) == [4, 1]
    assert match.team(TeamColour.ORANGE) == [3, 2]
    assert match.winning_team == []


async def test_numbering_in_parallel(ready: Services) -> None:
    matches, _ = await run_together(*(create_match(ready) for _ in range(15)))

    assert sorted(match.number for match in matches) == list(range(1, 16))


async def test_numbering_is_per_guild(ready: Services) -> None:
    await create_match(ready)
    other_lobby = await create_lobby(ready, MISSING, OTHER_GUILD)
    other_match = await ready.matches.create(other_lobby, blue=[1, 2], orange=[3, 4], map_name=None)

    assert other_match.number == 1
    await ready.matches.report(OTHER_GUILD, 1, TeamColour.BLUE)

    assert (await ready.matches.get(GUILD, 1)).status is MatchStatus.ONGOING
    assert await get_elos(ready, EVERYONE) == [0, 0, 0, 0]


async def test_recent(ready: Services) -> None:
    for _ in range(3):
        await create_match(ready)

    matches = await ready.matches.recent(GUILD, 2)

    assert [match.number for match in matches] == [3, 2]
    assert await ready.matches.recent(OTHER_GUILD, 2) == []


async def test_set_category(ready: Services) -> None:
    match = await create_match(ready)
    await ready.matches.set_category(match.id, 123)
    assert (await ready.matches.get(GUILD, match.number)).category_id == 123

    await ready.matches.set_category(match.id, None)
    assert (await ready.matches.get(GUILD, match.number)).category_id is None


@pytest.mark.parametrize(
    ("winner", "winners", "losers"),
    [(TeamColour.BLUE, BLUE, ORANGE), (TeamColour.ORANGE, ORANGE, BLUE)],
)
async def test_report(
    ready: Services, winner: TeamColour, winners: list[int], losers: list[int]
) -> None:
    match = await report_new_match(ready, winner)

    assert match.status is MatchStatus.REPORTED
    assert match.winning_team == winners

    for user_id in winners:
        assert await get_record(ready, user_id) == (WIN_ELO, 1, 0)

    for user_id in losers:
        assert await get_record(ready, user_id) == (-LOSS_ELO, 0, 1)


async def test_missing_matches(ready: Services) -> None:
    await create_match(ready)
    matches = ready.matches
    calls = [
        matches.get(GUILD, MISSING),
        matches.get(OTHER_GUILD, 1),
        matches.report(OTHER_GUILD, 1, TeamColour.BLUE),
        matches.cancel(GUILD, MISSING),
        matches.undo(GUILD, 10**15),
        matches.replace(GUILD, MISSING, leaving_id=1, joining_id=2),
    ]

    for call in calls:
        with pytest.raises(AthenaError, match="There's no match #"):
            await call


async def test_double_report_from_two_processes(ready: Services, database: Database) -> None:
    other_process = build_services(database)
    match = await create_match(ready)

    worked, refused = await run_together(
        ready.matches.report(GUILD, match.number, TeamColour.BLUE),
        other_process.matches.report(GUILD, match.number, TeamColour.ORANGE),
        ready.matches.report(GUILD, match.number, TeamColour.BLUE),
        other_process.matches.cancel(GUILD, match.number),
    )
    records = [await get_record(ready, user_id) for user_id in EVERYONE]

    assert len(worked) == 1
    assert len(refused) == 3
    assert sum(wins for _, wins, _ in records) in (0, 2)


async def test_changes_that_share_players_do_not_deadlock(
    ready: Services, database: Database
) -> None:
    """Reports, undos, rollbacks, resets and manual wins all lock the same people."""
    other_process = build_services(database)

    for _ in range(5):
        ongoing = [
            await create_match(ready, blue=[1, 2], orange=[3, 4]),
            await create_match(ready, blue=[4, 3], orange=[2, 1]),
        ]
        finished = [
            await report_new_match(ready, blue=[2, 4], orange=[1, 3]),
            await report_new_match(ready, blue=[3, 1], orange=[4, 2]),
        ]

        await run_together(
            *(ready.matches.report(GUILD, match.number, TeamColour.BLUE) for match in ongoing),
            *(other_process.matches.undo(GUILD, match.number) for match in finished),
            ready.matches.rollback(GUILD, 1),
            other_process.matches.rollback(GUILD, 4),
            ready.players.reset_all(GUILD),
            other_process.players.add_wins(GUILD, LOBBY, [4, 3, 2, 1]),
        )


async def test_parallel_reports_add_up(ready: Services) -> None:
    matches = [await create_match(ready) for _ in range(6)]
    await run_together(
        *(ready.matches.report(GUILD, match.number, TeamColour.BLUE) for match in matches)
    )

    assert await get_record(ready, 1) == (6 * WIN_ELO, 6, 0)
    assert await get_record(ready, 3) == (-6 * LOSS_ELO, 0, 6)


async def test_deleted_lobby_does_not_block_reports(ready: Services) -> None:
    match = await create_match(ready)
    await ready.lobbies.delete(GUILD, LOBBY)
    await ready.matches.report(GUILD, match.number, TeamColour.BLUE)

    assert await get_elos(ready, EVERYONE) == [WIN_ELO, WIN_ELO, -LOSS_ELO, -LOSS_ELO]


async def test_players_who_unregistered_are_skipped(ready: Services) -> None:
    match = await create_match(ready)
    await ready.players.unregister(GUILD, 1)
    result = await ready.matches.report(GUILD, match.number, TeamColour.BLUE)

    assert sorted(player.user_id for player in result.players) == [2, 3, 4]

    await ready.matches.undo(GUILD, match.number)
    assert await get_elos(ready, [2, 3, 4]) == [0, 0, 0]
