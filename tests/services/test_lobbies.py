import pytest

from athena.constants import (
    MAX_ELO_PER_MATCH,
    MAX_LOBBIES_PER_GUILD,
    MAX_MAPS_PER_LOBBY,
    MAX_QUEUE_SIZE,
)
from athena.errors import AthenaError
from athena.services.container import Services
from athena.services.lobbies import NOT_A_LOBBY, LobbyNumbers
from tests.services.helpers import GUILD, LOBBY, MISSING, OTHER_GUILD, OTHER_LOBBY, run_together

SQL_NAME = "'; DROP TABLE lobbies;--"


@pytest.mark.parametrize(
    ("numbers", "message"),
    [
        (LobbyNumbers(2, 1, 5, 2), "Queue size has to be from"),
        (LobbyNumbers(MAX_QUEUE_SIZE + 2, 1, 5, 2), "Queue size has to be from"),
        (LobbyNumbers(5, 1, 5, 2), "even number"),
        (LobbyNumbers(4, 0, 5, 2), "Party size"),
        (LobbyNumbers(4, 5, 5, 2), "Party size"),
        (LobbyNumbers(4, 1, -1, 2), "Elo per match"),
        (LobbyNumbers(4, 1, 5, MAX_ELO_PER_MATCH + 1), "Elo per match"),
    ],
)
def test_refused_numbers(numbers: LobbyNumbers, message: str) -> None:
    with pytest.raises(AthenaError, match=message):
        numbers.check()


@pytest.mark.parametrize(
    "numbers",
    [LobbyNumbers(4, 4, 0, 0), LobbyNumbers(MAX_QUEUE_SIZE, 1, MAX_ELO_PER_MATCH, 1)],
)
def test_allowed_numbers(numbers: LobbyNumbers) -> None:
    numbers.check()


async def test_create_and_list(services: Services) -> None:
    assert await services.lobbies.create(GUILD, OTHER_LOBBY) == 1
    assert await services.lobbies.create(GUILD, LOBBY) == 2
    assert await services.lobbies.create(OTHER_GUILD, MISSING) == 1

    lobbies = await services.lobbies.all(GUILD)

    assert [lobby.channel_id for lobby in lobbies] == [LOBBY, OTHER_LOBBY]


async def test_same_channel_twice(services: Services) -> None:
    worked, refused = await run_together(*(services.lobbies.create(GUILD, LOBBY) for _ in range(5)))

    assert worked == [1]
    assert {error.message for error in refused} == {"This channel's already a lobby."}


async def test_lobby_limit_holds_in_parallel(services: Services) -> None:
    attempts = MAX_LOBBIES_PER_GUILD + 2
    worked, refused = await run_together(
        *(services.lobbies.create(GUILD, channel_id) for channel_id in range(1, attempts + 1))
    )

    assert sorted(worked) == list(range(1, MAX_LOBBIES_PER_GUILD + 1))
    assert len(refused) == 2


async def test_other_guilds_cannot_touch_a_lobby(ready: Services) -> None:
    lobbies = ready.lobbies
    calls = [
        lobbies.get(OTHER_GUILD, LOBBY),
        lobbies.delete(OTHER_GUILD, LOBBY),
        lobbies.update_numbers(OTHER_GUILD, LOBBY, LobbyNumbers(6, 1, 1, 1)),
        lobbies.update_switches(OTHER_GUILD, LOBBY, pick_map=True),
        lobbies.add_map(OTHER_GUILD, LOBBY, "Mirage"),
        lobbies.remove_map(OTHER_GUILD, LOBBY, "Mirage"),
    ]

    for call in calls:
        with pytest.raises(AthenaError, match=NOT_A_LOBBY):
            await call

    lobby = await lobbies.get(GUILD, LOBBY)

    assert lobby.queue_size == 4
    assert lobby.pick_map is False


async def test_queue_size_is_locked_while_people_wait(ready: Services) -> None:
    await ready.queues.join(GUILD, LOBBY, 1)

    with pytest.raises(AthenaError, match="Clear the queue"):
        await ready.lobbies.update_numbers(GUILD, LOBBY, LobbyNumbers(6, 1, 5, 2))

    lobby = await ready.lobbies.update_numbers(GUILD, LOBBY, LobbyNumbers(4, 2, 9, 8))
    assert (lobby.party_size, lobby.win_elo, lobby.loss_elo) == (2, 9, 8)

    await ready.queues.clear(GUILD, LOBBY)
    lobby = await ready.lobbies.update_numbers(GUILD, LOBBY, LobbyNumbers(6, 2, 9, 8))
    assert lobby.queue_size == 6


async def test_switches_and_numbers_do_not_overwrite_each_other(ready: Services) -> None:
    await run_together(
        ready.lobbies.update_switches(GUILD, LOBBY, negative_elo=False),
        ready.lobbies.update_switches(GUILD, LOBBY, pick_map=True),
        ready.lobbies.update_numbers(GUILD, LOBBY, LobbyNumbers(8, 2, 7, 3)),
    )
    lobby = await ready.lobbies.get(GUILD, LOBBY)

    assert (lobby.negative_elo, lobby.pick_map, lobby.pick_teams) == (False, True, True)
    assert (lobby.queue_size, lobby.party_size) == (8, 2)


async def test_delete_also_clears_the_queue_and_maps(ready: Services) -> None:
    await ready.lobbies.add_map(GUILD, LOBBY, "Mirage")
    await ready.queues.join(GUILD, LOBBY, 1)
    await ready.lobbies.delete(GUILD, LOBBY)

    with pytest.raises(AthenaError, match=NOT_A_LOBBY):
        await ready.queues.join(GUILD, LOBBY, 2)

    await ready.lobbies.create(GUILD, LOBBY)
    shown = await ready.queues.show(GUILD, LOBBY)

    assert shown.queue.everyone == []
    assert shown.lobby.map_names == []


async def test_maps(ready: Services) -> None:
    assert await ready.lobbies.add_map(GUILD, LOBBY, "  Dust   II ") == "Dust II"
    await ready.lobbies.add_map(GUILD, LOBBY, SQL_NAME)

    with pytest.raises(AthenaError, match="already in the map pool"):
        await ready.lobbies.add_map(GUILD, LOBBY, "dust ii")

    assert set((await ready.lobbies.get(GUILD, LOBBY)).map_names) == {"Dust II", SQL_NAME}
    assert await ready.lobbies.remove_map(GUILD, LOBBY, "DUST II") == "Dust II"
    assert (await ready.lobbies.get(GUILD, LOBBY)).map_names == [SQL_NAME]

    with pytest.raises(AthenaError, match="isn't in the map pool"):
        await ready.lobbies.remove_map(GUILD, LOBBY, "Dust II")


async def test_maps_that_mysql_would_call_equal(ready: Services) -> None:
    """The default collation ignores accents and can't tell emojis apart."""
    names = {"Café", "Cafe", "\N{FIRE}", "\N{WATER WAVE}"}

    for name in names:
        await ready.lobbies.add_map(GUILD, LOBBY, name)

    assert set((await ready.lobbies.get(GUILD, LOBBY)).map_names) == names


async def test_map_limit_holds_in_parallel(ready: Services) -> None:
    attempts = MAX_MAPS_PER_LOBBY + 2
    worked, refused = await run_together(
        *(ready.lobbies.add_map(GUILD, LOBBY, f"Map {number}") for number in range(attempts))
    )

    assert len(worked) == MAX_MAPS_PER_LOBBY
    assert len(refused) == 2
