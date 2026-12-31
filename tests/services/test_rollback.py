import pytest

from athena.domain.enums import MatchStatus, TeamColour
from athena.errors import AthenaError
from athena.services.container import Services
from tests.services.helpers import (
    EVERYONE,
    GUILD,
    LOBBY,
    LOSS_ELO,
    WIN_ELO,
    create_match,
    get_elos,
    get_record,
    report_new_match,
)


async def test_rollback_only_touches_wins(ready: Services) -> None:
    won = await report_new_match(ready, TeamColour.BLUE)
    lost = await report_new_match(ready, TeamColour.ORANGE)
    ongoing = await create_match(ready)
    result = await ready.matches.rollback(GUILD, 1)

    assert result.match_numbers == [won.number]
    assert (await ready.matches.get(GUILD, won.number)).status is MatchStatus.ROLLED_BACK
    assert (await ready.matches.get(GUILD, lost.number)).status is MatchStatus.REPORTED
    assert (await ready.matches.get(GUILD, ongoing.number)).status is MatchStatus.ONGOING
    assert await get_record(ready, 1) == (-LOSS_ELO, 0, 1)
    assert await get_record(ready, 3) == (WIN_ELO, 1, 0)

    with pytest.raises(AthenaError, match="was rolled back, so you can't undo it"):
        await ready.matches.undo(GUILD, won.number)

    again = await ready.matches.rollback(GUILD, 1)
    assert (again.match_numbers, again.players) == ([], [])


async def test_rollback_adds_everything_up_before_the_floor(ready: Services) -> None:
    """Player 2 won with the cheater, then lost to them, so both matches cancel out."""
    await ready.lobbies.update_switches(GUILD, LOBBY, negative_elo=False)
    await report_new_match(ready, blue=[1, 2], orange=[3, 4])
    await report_new_match(ready, blue=[1, 3], orange=[2, 4])
    await ready.matches.rollback(GUILD, 1)

    assert await get_elos(ready, EVERYONE) == [0, 0, 0, 0]


async def test_rollback_works_after_the_cheater_unregistered(ready: Services) -> None:
    await report_new_match(ready)
    await ready.players.unregister(GUILD, 1)
    result = await ready.matches.rollback(GUILD, 1)

    assert result.match_numbers == [1]
    assert await get_elos(ready, [2, 3, 4]) == [0, 0, 0]
