from dataclasses import replace

import pytest

from athena.constants import MAX_QUEUE_SIZE, MIN_QUEUE_SIZE
from athena.domain.enums import QueuePhase, TeamColour
from athena.domain.lobby_queue import (
    MAP_NOT_IN_POOL,
    NOT_BLUE_CAPTAIN,
    NOT_PICKING_MAP,
    NOT_PICKING_TEAMS,
    NOT_QUEUEING,
    NOT_YOUR_PICK,
    PLAYER_NOT_AVAILABLE,
    LobbyQueue,
    QueueRules,
)
from athena.errors import AthenaError

MAPS = ("Mirage", "Dust II")
EVEN_SIZES = range(MIN_QUEUE_SIZE, MAX_QUEUE_SIZE + 1, 2)

PICK_BOTH = QueueRules(size=4, pick_teams=True, pick_map=True, maps=MAPS)
PICK_MAP = replace(PICK_BOTH, pick_teams=False)
PICK_NOTHING = replace(PICK_MAP, pick_map=False)


def full_queue(rules: QueueRules) -> LobbyQueue:
    queue = LobbyQueue()

    for user_id in range(1, rules.size + 1):
        queue.join([user_id], rules)

    return queue


def pick_everyone(queue: LobbyQueue) -> list[TeamColour]:
    """Pick until the teams are full. Returns whose turn each pick was."""
    turns = []

    while queue.phase is QueuePhase.PICKING_TEAMS:
        turns.append(queue.picking_team)
        queue.pick_player(queue.picking_captain, queue.waiting[-1])

    return turns


@pytest.mark.parametrize("size", EVEN_SIZES)
@pytest.mark.parametrize("pick_teams", [True, False])
@pytest.mark.parametrize("pick_map", [True, False])
@pytest.mark.parametrize("maps", [MAPS, ()])
def test_full_queue_becomes_two_fair_teams(
    size: int, pick_teams: bool, pick_map: bool, maps: tuple[str, ...]
) -> None:
    queue = full_queue(QueueRules(size, pick_teams, pick_map, maps))
    turns = pick_everyone(queue)

    if pick_teams:
        expected_turns = [TeamColour.BLUE, TeamColour.ORANGE] * (size // 2)
        assert turns == expected_turns[: size - 3]
    else:
        assert turns == []

    if pick_map and maps:
        assert queue.phase is QueuePhase.PICKING_MAP
        assert queue.map_name is None
        queue.pick_map(queue.blue[0], maps[0])

    assert queue.phase is QueuePhase.READY
    assert queue.map_name in (maps or (None,))
    assert queue.waiting == []
    assert len(queue.blue) == len(queue.orange) == size // 2
    assert sorted(queue.everyone) == list(range(1, size + 1))


def test_captains_do_not_change_while_picking() -> None:
    queue = full_queue(replace(PICK_BOTH, size=10))
    captains = (queue.blue[0], queue.orange[0])

    pick_everyone(queue)

    assert (queue.blue[0], queue.orange[0]) == captains


def test_queue_waits_until_it_is_full() -> None:
    queue = LobbyQueue()
    queue.join([1, 2, 3], PICK_BOTH)

    assert queue.is_queueing
    assert queue.waiting == [1, 2, 3]
    assert queue.rules is None


def test_cannot_join_twice() -> None:
    queue = LobbyQueue()
    queue.join([1], PICK_BOTH)

    with pytest.raises(AthenaError, match="<@1> is already in the queue"):
        queue.join([2, 1], PICK_BOTH)

    assert queue.waiting == [1]


def test_party_needs_enough_room() -> None:
    queue = LobbyQueue()
    queue.join([1, 2, 3], PICK_BOTH)

    with pytest.raises(AthenaError, match="1 left"):
        queue.join([4, 5], PICK_BOTH)

    assert queue.waiting == [1, 2, 3]


def test_leave() -> None:
    queue = LobbyQueue()
    queue.join([1, 2], PICK_BOTH)
    queue.leave(1)

    assert queue.waiting == [2]

    with pytest.raises(AthenaError, match="<@1> isn't in the queue"):
        queue.leave(1)


@pytest.mark.parametrize("rules", [PICK_BOTH, PICK_MAP])
def test_queue_is_locked_while_picking(rules: QueueRules) -> None:
    queue = full_queue(rules)

    with pytest.raises(AthenaError, match=NOT_QUEUEING):
        queue.join([99], rules)

    with pytest.raises(AthenaError, match=NOT_QUEUEING):
        queue.leave(1)


def test_refused_player_picks() -> None:
    queue = full_queue(replace(PICK_BOTH, size=6))
    blue_captain, orange_captain = queue.blue[0], queue.orange[0]
    available = queue.waiting[0]

    for captain_id in (orange_captain, available, 99):
        with pytest.raises(AthenaError, match=NOT_YOUR_PICK):
            queue.pick_player(captain_id, available)

    for user_id in (blue_captain, orange_captain, 99):
        with pytest.raises(AthenaError, match=PLAYER_NOT_AVAILABLE):
            queue.pick_player(blue_captain, user_id)

    queue.pick_player(blue_captain, available)

    with pytest.raises(AthenaError, match=NOT_YOUR_PICK):
        queue.pick_player(blue_captain, queue.waiting[0])


def test_picks_only_work_in_their_own_phase() -> None:
    empty_queue = LobbyQueue()

    with pytest.raises(AthenaError, match=NOT_PICKING_TEAMS):
        empty_queue.pick_player(1, 2)

    with pytest.raises(AthenaError, match=NOT_PICKING_MAP):
        empty_queue.pick_map(1, "Mirage")

    picking_teams = full_queue(PICK_BOTH)

    with pytest.raises(AthenaError, match=NOT_PICKING_MAP):
        picking_teams.pick_map(picking_teams.blue[0], "Mirage")


def test_map_pick() -> None:
    queue = full_queue(PICK_MAP)

    with pytest.raises(AthenaError, match=NOT_BLUE_CAPTAIN):
        queue.pick_map(queue.orange[0], "Mirage")

    with pytest.raises(AthenaError, match=MAP_NOT_IN_POOL):
        queue.pick_map(queue.blue[0], "Nuke")

    queue.pick_map(queue.blue[0], "dust  ii")

    assert queue.map_name == "Dust II"
    assert queue.phase is QueuePhase.READY


def test_rules_freeze_when_the_queue_fills() -> None:
    """Whoever fills the queue brings the latest settings, and those stay for the match."""
    queue = LobbyQueue()
    queue.join([1, 2, 3], PICK_NOTHING)
    queue.join([4], PICK_BOTH)

    assert queue.rules == PICK_BOTH
    assert queue.phase is QueuePhase.PICKING_TEAMS


@pytest.mark.parametrize("rules", [PICK_BOTH, PICK_MAP])
@pytest.mark.parametrize("dropped", [1, 2, 3, 4])
def test_drop_while_picking_sends_everyone_back(rules: QueueRules, dropped: int) -> None:
    queue = full_queue(rules)

    assert queue.drop(dropped) is True
    assert queue.is_queueing
    assert queue.rules is None
    assert queue.blue == queue.orange == []
    assert sorted(queue.waiting) == sorted({1, 2, 3, 4} - {dropped})

    queue.join([5], rules)
    assert not queue.is_queueing


def test_drop_someone_who_is_not_there() -> None:
    queue = full_queue(PICK_BOTH)

    assert queue.drop(99) is False
    assert queue.phase is QueuePhase.PICKING_TEAMS


def test_clear() -> None:
    queue = full_queue(PICK_MAP)
    queue.clear()

    assert queue == LobbyQueue()
