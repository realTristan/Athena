import pytest

from athena.constants import LEADERBOARD_SIZE, MAX_ELO, MAX_MATCHES_PLAYED
from athena.errors import AthenaError
from athena.services.container import Services
from athena.services.players import Stat
from tests.services.helpers import (
    EVERYONE,
    GUILD,
    LOBBY,
    LOSS_ELO,
    MISSING,
    OTHER_GUILD,
    WIN_ELO,
    get_elos,
    get_record,
    register,
    run_together,
)

SQL_NAME = "x'); DROP TABLE x;--"


@pytest.mark.parametrize("name", [SQL_NAME, '" OR 1=1 #', "%s %(id)s :id", "\\'\\", "\N{FIRE}é"])
async def test_names_are_stored_as_typed(services: Services, name: str) -> None:
    await services.players.register(GUILD, 1, name)
    assert (await services.players.get(GUILD, 1)).name == name

    await services.players.rename(GUILD, 1, "Sam")
    await services.players.rename(GUILD, 1, name)
    assert (await services.players.get(GUILD, 1)).name == name


async def test_new_players_start_at_zero(services: Services) -> None:
    player = await services.players.register(GUILD, 1, "Sam")

    assert (player.elo, player.wins, player.losses, player.matches_played) == (0, 0, 0, 0)


async def test_registering_twice_at_once(services: Services) -> None:
    worked, refused = await run_together(
        *(services.players.register(GUILD, 1, f"Name {number}") for number in range(5))
    )

    assert len(worked) == 1
    assert {error.message for error in refused} == {"<@1> is already registered."}


async def test_many_people_registering_at_once(services: Services) -> None:
    user_ids = range(1, 31)
    worked, _ = await run_together(
        *(services.players.register(GUILD, user_id, "Sam") for user_id in user_ids)
    )

    assert len(worked) == len(user_ids)


async def test_same_user_in_two_guilds(services: Services) -> None:
    await services.players.register(GUILD, 1, "Here")
    await services.players.register(OTHER_GUILD, 1, "There")
    await services.players.set_stat(GUILD, 1, Stat.ELO, 50)
    await services.players.reset_all(GUILD)
    await services.players.unregister(GUILD, 1)

    assert await services.players.find(GUILD, 1) is None
    assert (await services.players.get(OTHER_GUILD, 1)).name == "There"


async def test_unregistered_players_are_refused(ready: Services) -> None:
    players = ready.players
    calls = [
        players.get(GUILD, MISSING),
        players.unregister(GUILD, MISSING),
        players.rename(GUILD, MISSING, "Sam"),
        players.set_stat(GUILD, MISSING, Stat.ELO, 1),
        players.reset(GUILD, MISSING),
        players.add_wins(GUILD, LOBBY, [1, MISSING]),
        players.add_losses(GUILD, LOBBY, [1, MISSING]),
        players.get(OTHER_GUILD, 1),
    ]

    for call in calls:
        with pytest.raises(AthenaError, match="isn't registered"):
            await call

    assert await get_record(ready, 1) == (0, 0, 0)


@pytest.mark.parametrize(
    ("stat", "amount"),
    [(Stat.ELO, MAX_ELO), (Stat.ELO, -MAX_ELO), (Stat.WINS, 0), (Stat.LOSSES, MAX_MATCHES_PLAYED)],
)
async def test_set_stat(ready: Services, stat: Stat, amount: int) -> None:
    await ready.players.set_stat(GUILD, 1, stat, amount)

    assert getattr(await ready.players.get(GUILD, 1), stat.value) == amount


@pytest.mark.parametrize(
    ("stat", "amount"),
    [
        (Stat.ELO, MAX_ELO + 1),
        (Stat.ELO, -MAX_ELO - 1),
        (Stat.WINS, -1),
        (Stat.LOSSES, MAX_MATCHES_PLAYED + 1),
    ],
)
async def test_set_stat_limits(ready: Services, stat: Stat, amount: int) -> None:
    with pytest.raises(AthenaError, match="That has to be from"):
        await ready.players.set_stat(GUILD, 1, stat, amount)


async def test_wins_and_losses_count_once_per_player(ready: Services) -> None:
    winners = await ready.players.add_wins(GUILD, LOBBY, [1, 2, 1])
    losers = await ready.players.add_losses(GUILD, LOBBY, [2, 3])

    assert [player.user_id for player in winners] == [1, 2]
    assert [player.user_id for player in losers] == [2, 3]
    assert await get_record(ready, 1) == (WIN_ELO, 1, 0)
    assert await get_record(ready, 2) == (WIN_ELO - LOSS_ELO, 1, 1)
    assert await get_record(ready, 3) == (-LOSS_ELO, 0, 1)


async def test_losses_respect_the_floor(ready: Services) -> None:
    await ready.lobbies.update_switches(GUILD, LOBBY, negative_elo=False)
    await ready.players.set_stat(GUILD, 1, Stat.ELO, 1)
    await ready.players.add_losses(GUILD, LOBBY, [1])

    assert await get_record(ready, 1) == (0, 0, 1)


async def test_parallel_wins_all_count(ready: Services) -> None:
    await run_together(
        *(ready.players.add_wins(GUILD, LOBBY, EVERYONE) for _ in range(5)),
        *(ready.players.add_wins(GUILD, LOBBY, EVERYONE[::-1]) for _ in range(5)),
    )

    assert await get_elos(ready, EVERYONE) == [10 * WIN_ELO] * len(EVERYONE)


async def test_reset(ready: Services) -> None:
    await ready.players.add_wins(GUILD, LOBBY, [1, 2])
    await ready.players.add_losses(GUILD, LOBBY, [1])
    await ready.players.reset(GUILD, 1)

    assert await get_record(ready, 1) == (0, 0, 0)
    assert await get_record(ready, 2) == (WIN_ELO, 1, 0)


async def test_reset_all_returns_the_new_stats(ready: Services) -> None:
    await ready.players.add_wins(GUILD, LOBBY, EVERYONE)
    players = await ready.players.reset_all(GUILD)

    assert sorted(player.user_id for player in players) == EVERYONE
    assert {(player.elo, player.wins, player.losses) for player in players} == {(0, 0, 0)}


async def test_leaderboard_order_and_size(services: Services) -> None:
    await register(services, range(1, LEADERBOARD_SIZE + 3))
    await register(services, [MISSING], OTHER_GUILD)
    await services.players.set_stat(GUILD, 5, Stat.ELO, 10)
    await services.players.set_stat(GUILD, 6, Stat.ELO, 10)
    await services.players.set_stat(GUILD, 6, Stat.WINS, 1)

    leaderboard = await services.players.leaderboard(GUILD)
    user_ids = [player.user_id for player in leaderboard]

    assert user_ids[:4] == [6, 5, 1, 2]
    assert len(user_ids) == LEADERBOARD_SIZE
