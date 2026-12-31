import pytest

from athena.domain.enums import MatchStatus, QueuePhase
from athena.domain.lobby_queue import NOT_QUEUEING
from athena.errors import AthenaError
from athena.services.container import Services
from athena.services.lobbies import NOT_A_LOBBY
from athena.services.queues import QueueUpdate
from tests.services.helpers import (
    EVERYONE,
    GUILD,
    LOBBY,
    LOSS_ELO,
    MISSING,
    OTHER_GUILD,
    OTHER_LOBBY,
    WIN_ELO,
    create_lobby,
    register,
    run_together,
)


async def fill(services: Services) -> QueueUpdate:
    for user_id in EVERYONE:
        update = await services.queues.join(GUILD, LOBBY, user_id)

    return update


async def pick_next(services: Services, update: QueueUpdate) -> QueueUpdate:
    return await services.queues.pick_player(
        GUILD,
        LOBBY,
        captain_id=update.queue.picking_captain,
        user_id=update.queue.waiting[0],
    )


async def test_full_flow_with_team_and_map_picks(ready: Services) -> None:
    await ready.lobbies.add_map(GUILD, LOBBY, "Mirage")
    await ready.lobbies.update_switches(GUILD, LOBBY, pick_map=True)

    update = await fill(ready)
    assert update.queue.phase is QueuePhase.PICKING_TEAMS
    assert update.match is None

    update = await pick_next(ready, update)
    assert update.queue.phase is QueuePhase.PICKING_MAP

    update = await ready.queues.pick_map(
        GUILD, LOBBY, captain_id=update.queue.blue[0], map_name="mirage"
    )
    assert update.match is not None

    match = await ready.matches.get(GUILD, update.match.number)
    shown = await ready.queues.show(GUILD, LOBBY)

    assert match.status is MatchStatus.ONGOING
    assert match.map_name == "Mirage"
    assert (match.win_elo, match.loss_elo) == (WIN_ELO, LOSS_ELO)
    assert sorted(match.players, key=lambda spot: spot.user_id)[0].elo_change is None
    assert shown.queue.everyone == []


async def test_random_teams_start_right_away(ready: Services) -> None:
    await ready.lobbies.update_switches(GUILD, LOBBY, pick_teams=False)
    update = await fill(ready)

    assert update.match is not None
    assert update.match.map_name is None

    await ready.queues.join(GUILD, LOBBY, 1)


async def test_settings_changed_while_picking_do_not_apply(ready: Services) -> None:
    await ready.lobbies.add_map(GUILD, LOBBY, "Mirage")
    update = await fill(ready)

    await ready.lobbies.update_switches(GUILD, LOBBY, pick_map=True)
    await ready.lobbies.remove_map(GUILD, LOBBY, "Mirage")
    update = await pick_next(ready, update)

    assert update.match is not None
    assert update.match.map_name == "Mirage"


async def test_last_spot_only_goes_to_one_person(ready: Services) -> None:
    await register(ready, [5, 6])

    for user_id in (1, 2, 3):
        await ready.queues.join(GUILD, LOBBY, user_id)

    worked, refused = await run_together(
        *(ready.queues.join(GUILD, LOBBY, user_id) for user_id in (4, 5, 6))
    )

    assert len(worked) == 1
    assert len(worked[0].queue.everyone) == 4
    assert {error.message for error in refused} == {NOT_QUEUEING}


async def test_everyone_joining_at_once_makes_separate_matches(ready: Services) -> None:
    await register(ready, range(5, 13))
    await ready.lobbies.update_switches(GUILD, LOBBY, pick_teams=False)

    updates, _ = await run_together(
        *(ready.queues.join(GUILD, LOBBY, user_id) for user_id in range(1, 13))
    )
    matches = [update.match for update in updates if update.match is not None]
    played = [spot.user_id for match in matches for spot in match.players]

    assert [match.number for match in matches] == [1, 2, 3]
    assert sorted(played) == list(range(1, 13))


async def test_one_player_cannot_join_two_lobbies(ready: Services) -> None:
    await create_lobby(ready, OTHER_LOBBY)
    worked, refused = await run_together(
        ready.queues.join(GUILD, LOBBY, 1),
        ready.queues.join(GUILD, OTHER_LOBBY, 1),
    )

    queued_in = worked[0].lobby.channel_id
    assert [error.message for error in refused] == [f"<@1> is already queued in <#{queued_in}>."]


async def test_queues_are_per_guild(ready: Services) -> None:
    await create_lobby(ready, OTHER_LOBBY, OTHER_GUILD)
    await register(ready, [1], OTHER_GUILD)
    await ready.queues.join(GUILD, LOBBY, 1)
    await ready.queues.join(OTHER_GUILD, OTHER_LOBBY, 1)

    with pytest.raises(AthenaError, match=NOT_A_LOBBY):
        await ready.queues.join(OTHER_GUILD, LOBBY, 1)

    await ready.queues.drop_player(OTHER_GUILD, 1)
    shown = await ready.queues.show(GUILD, LOBBY)

    assert shown.queue.waiting == [1]


async def test_unregistered_players_cannot_join(ready: Services) -> None:
    with pytest.raises(AthenaError, match="isn't registered"):
        await ready.queues.join(GUILD, LOBBY, MISSING)


async def test_leave_and_clear(ready: Services) -> None:
    await ready.queues.join(GUILD, LOBBY, 1)
    await ready.queues.join(GUILD, LOBBY, 2)

    update = await ready.queues.leave(GUILD, LOBBY, 1)
    assert update.queue.waiting == [2]

    update = await ready.queues.clear(GUILD, LOBBY)
    assert update.queue.everyone == []


async def test_dropping_a_captain_reopens_the_queue(ready: Services) -> None:
    update = await fill(ready)
    captain_id = update.queue.blue[0]

    await ready.queues.drop_player(GUILD, captain_id)
    shown = await ready.queues.show(GUILD, LOBBY)

    assert shown.queue.is_queueing
    assert sorted(shown.queue.waiting) == sorted(set(EVERYONE) - {captain_id})


async def test_changing_a_shown_queue_does_not_change_the_real_one(ready: Services) -> None:
    update = await ready.queues.join(GUILD, LOBBY, 1)
    update.queue.waiting.clear()

    shown = await ready.queues.show(GUILD, LOBBY)
    shown.queue.waiting.clear()

    assert (await ready.queues.show(GUILD, LOBBY)).queue.waiting == [1]


async def test_failed_match_save_can_be_retried(
    ready: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    update = await fill(ready)

    async def lose_connection(*_: object, **__: object) -> None:
        raise ConnectionError

    with monkeypatch.context() as patch:
        patch.setattr(ready.matches, "create", lose_connection)

        with pytest.raises(ConnectionError):
            await pick_next(ready, update)

    shown = await ready.queues.show(GUILD, LOBBY)
    assert shown.queue == update.queue

    update = await pick_next(ready, shown)

    assert update.match is not None
    assert update.match.number == 1
