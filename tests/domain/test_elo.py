import pytest

from athena.domain.elo import apply_floor, loss_change, undo_change, win_change


@pytest.mark.parametrize(
    ("elo", "allow_negative", "expected"),
    [(5, False, 5), (0, False, 0), (-3, False, 0), (-3, True, -3)],
)
def test_floor(elo: int, allow_negative: bool, expected: int) -> None:
    assert apply_floor(elo, allow_negative=allow_negative) == expected


@pytest.mark.parametrize(
    ("current_elo", "allow_negative", "expected"),
    [
        (10, False, -2),
        (2, False, -2),
        (1, False, -1),
        (0, False, 0),
        (-5, False, 0),
        (1, True, -2),
        (-5, True, -2),
    ],
)
def test_loss_only_takes_what_the_floor_allows(
    current_elo: int, allow_negative: bool, expected: int
) -> None:
    assert loss_change(current_elo, 2, allow_negative=allow_negative) == expected


@pytest.mark.parametrize("allow_negative", [True, False])
@pytest.mark.parametrize("elo", [0, 1, 2, 50])
def test_undo_is_exact(elo: int, allow_negative: bool) -> None:
    loss = loss_change(elo, 2, allow_negative=allow_negative)
    win = win_change(5)

    assert undo_change(elo + loss, loss, allow_negative=allow_negative) == elo
    assert undo_change(elo + win, win, allow_negative=allow_negative) == elo


def test_undo_stops_at_zero_after_other_losses() -> None:
    assert undo_change(3, 5, allow_negative=False) == 0
    assert undo_change(3, 5, allow_negative=True) == -2


@pytest.mark.parametrize("change", [0, 5])
def test_undo_does_not_lift_someone_already_under_zero(change: int) -> None:
    assert undo_change(-10 + change, change, allow_negative=False) == -10
