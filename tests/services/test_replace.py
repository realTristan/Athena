import pytest

from athena.domain.enums import TeamColour
from athena.errors import AthenaError
from athena.services.container import Services
from tests.services.helpers import (
    BLUE,
    EVERYONE,
    GUILD,
    MISSING,
    WIN_ELO,
    create_match,
    get_elos,
    get_record,
    register,
    report_new_match,
)


async def test_replaced_captain(ready: Services) -> None:
    await register(ready, [5])
    match = await create_match(ready)
    await ready.matches.replace(GUILD, match.number, leaving_id=1, joining_id=5)

    changed = await ready.matches.get(GUILD, match.number)
    assert changed.team(TeamColour.BLUE) == [5, 2]

    await ready.matches.report(GUILD, match.number, TeamColour.BLUE)
    assert await get_record(ready, 1) == (0, 0, 0)
    assert await get_record(ready, 5) == (WIN_ELO, 1, 0)


async def test_replacing_after_an_undo_moves_the_result(ready: Services) -> None:
    await register(ready, [5])
    match = await report_new_match(ready)
    await ready.matches.undo(GUILD, match.number)
    await ready.matches.replace(GUILD, match.number, leaving_id=1, joining_id=5)
    await ready.matches.report(GUILD, match.number, TeamColour.BLUE)
    await ready.matches.undo(GUILD, match.number)

    assert await get_elos(ready, [*EVERYONE, 5]) == [0, 0, 0, 0, 0]


@pytest.mark.parametrize(
    ("leaving_id", "joining_id", "message"),
    [
        (5, 1, "<@5> isn't in match #1"),
        (1, 3, "<@3> is already in match #1"),
        (1, 1, "<@1> is already in match #1"),
        (1, MISSING, "<@999> isn't registered"),
    ],
)
async def test_refused_replacements(
    ready: Services, leaving_id: int, joining_id: int, message: str
) -> None:
    await create_match(ready)

    with pytest.raises(AthenaError, match=message):
        await ready.matches.replace(GUILD, 1, leaving_id=leaving_id, joining_id=joining_id)

    assert (await ready.matches.get(GUILD, 1)).team(TeamColour.BLUE) == BLUE


async def test_finished_matches_cannot_be_changed(ready: Services) -> None:
    await register(ready, [5])
    match = await report_new_match(ready)

    with pytest.raises(AthenaError, match="already reported"):
        await ready.matches.replace(GUILD, match.number, leaving_id=1, joining_id=5)

    with pytest.raises(AthenaError, match="already reported"):
        await ready.matches.cancel(GUILD, match.number)
