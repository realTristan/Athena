"""Elo maths."""

LOWEST_ELO_WITHOUT_NEGATIVES = 0


def apply_floor(elo: int, *, allow_negative: bool) -> int:
    """Stop elo from going under zero, unless the lobby allows it."""
    if allow_negative:
        return elo

    return max(elo, LOWEST_ELO_WITHOUT_NEGATIVES)


def win_change(win_elo: int) -> int:
    """How much elo a win gives."""
    return win_elo


def loss_change(current_elo: int, loss_elo: int, *, allow_negative: bool) -> int:
    """How much elo a loss really takes, as zero or a negative number.

    Someone on 1 elo who loses 2 in a lobby without negative elo only drops by 1, so that's the
    number to store. Undoing the match then gives back exactly what was taken.
    """
    if not allow_negative and current_elo <= LOWEST_ELO_WITHOUT_NEGATIVES:
        return 0

    new_elo = apply_floor(current_elo - loss_elo, allow_negative=allow_negative)
    return new_elo - current_elo


def undo_change(current_elo: int, change: int, *, allow_negative: bool) -> int:
    """Take back an elo change without pushing anyone under zero.

    Someone who's already under zero got there in another lobby, so the floor doesn't lift them.
    """
    already_negative = current_elo < LOWEST_ELO_WITHOUT_NEGATIVES
    return apply_floor(current_elo - change, allow_negative=allow_negative or already_negative)
