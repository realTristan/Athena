import pytest

from athena.domain.enums import MatchStatus, TeamColour
from athena.errors import AthenaError
from athena.services.container import Services
from athena.services.lobbies import LobbyNumbers
from athena.services.players import Stat
from tests.services.helpers import (
    EVERYONE,
    GUILD,
    LOBBY,
    WIN_ELO,
    create_match,
    get_elos,
    get_record,
    report_new_match,
    run_together,
)


async def test_undo_twice_at_once_only_works_once(ready: Services) -> None:
    match = await report_new_match(ready)
    worked, refused = await run_together(
        ready.matches.undo(GUILD, match.number), ready.matches.undo(GUILD, match.number)
    )

    assert len(worked) == len(refused) == 1
    assert await get_elos(ready, EVERYONE) == [0, 0, 0, 0]


async def test_undo_uses_the_elo_from_when_it_was_played(ready: Services) -> None:
    """New settings, and losses cut short by the floor, don't change what gets taken back."""
    await ready.lobbies.update_switches(GUILD, LOBBY, negative_elo=False)
    await ready.players.set_stat(GUILD, 3, Stat.ELO, 1)
    match = await report_new_match(ready)
    assert await get_elos(ready, EVERYONE) == [WIN_ELO, WIN_ELO, 0, 0]

    await ready.lobbies.update_switches(GUILD, LOBBY, negative_elo=True)
    await ready.lobbies.update_numbers(GUILD, LOBBY, LobbyNumbers(4, 1, 100, 100))
    result = await ready.matches.undo(GUILD, match.number)

    assert result.match.status is MatchStatus.ONGOING
    assert result.match.winner is None
    assert {spot.elo_change for spot in result.match.players} == {None}
    assert await get_elos(ready, EVERYONE) == [0, 0, 1, 0]
    assert await get_record(ready, 1) == (0, 0, 0)

    await ready.matches.report(GUILD, match.number, TeamColour.ORANGE)
    assert await get_elos(ready, EVERYONE) == [0, 0, 1 + WIN_ELO, WIN_ELO]


async def test_undo_does_not_lift_players_under_zero(ready: Services) -> None:
    """Someone can be under zero from before the lobby stopped allowing it."""
    await ready.lobbies.update_switches(GUILD, LOBBY, negative_elo=False)
    await ready.players.set_stat(GUILD, 1, Stat.ELO, -10)
    match = await report_new_match(ready, TeamColour.ORANGE)
    await ready.matches.undo(GUILD, match.number)

    assert await get_record(ready, 1) == (-10, 0, 0)


async def test_cancelled_match_can_be_reopened(ready: Services) -> None:
    match = await create_match(ready)
    cancelled = await ready.matches.cancel(GUILD, match.number)
    assert cancelled.status is MatchStatus.CANCELLED

    with pytest.raises(AthenaError, match="already cancelled"):
        await ready.matches.report(GUILD, match.number, TeamColour.BLUE)

    result = await ready.matches.undo(GUILD, match.number)

    assert result.match.status is MatchStatus.ONGOING
    assert result.players == []
    assert await get_record(ready, 1) == (0, 0, 0)


async def test_ongoing_match_cannot_be_undone(ready: Services) -> None:
    match = await create_match(ready)

    with pytest.raises(AthenaError, match="isn't finished yet"):
        await ready.matches.undo(GUILD, match.number)


@pytest.mark.parametrize("restart", ["unregister", "reset", "reset_all"])
async def test_undo_leaves_fresh_stats_alone(ready: Services, restart: str) -> None:
    """A match from before someone's stats started over doesn't count for them anymore."""
    match = await report_new_match(ready)

    if restart == "unregister":
        await ready.players.unregister(GUILD, 1)
        await ready.players.register(GUILD, 1, "Back again")
    elif restart == "reset":
        await ready.players.reset(GUILD, 1)
    else:
        await ready.players.reset_all(GUILD)

    await ready.players.add_wins(GUILD, LOBBY, [1])
    await ready.matches.undo(GUILD, match.number)

    assert await get_record(ready, 1) == (WIN_ELO, 1, 0)


async def test_undo_skips_someone_who_registered_after_the_report(ready: Services) -> None:
    match = await create_match(ready)
    await ready.players.unregister(GUILD, 1)
    await ready.matches.report(GUILD, match.number, TeamColour.BLUE)
    await ready.players.register(GUILD, 1, "Back again")
    await ready.players.add_wins(GUILD, LOBBY, [1])

    await ready.matches.undo(GUILD, match.number)

    assert await get_record(ready, 1) == (WIN_ELO, 1, 0)
