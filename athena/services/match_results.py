"""Applies match results to players, and takes them back."""

from collections import Counter
from collections.abc import Sequence

from athena.database.models import Match, Player
from athena.domain.elo import loss_change, undo_change, win_change


def apply_result(match: Match, players: dict[int, Player]) -> None:
    """Update each player, and remember exactly how much elo they gained or lost."""
    for spot in match.players:
        player = players.get(spot.user_id)

        if player is None:
            continue

        if spot.team is match.winner:
            spot.elo_change = win_change(match.win_elo)
            player.wins += 1
        else:
            spot.elo_change = loss_change(
                player.elo, match.loss_elo, allow_negative=match.negative_elo
            )
            player.losses += 1

        player.elo += spot.elo_change


def revert_results(matches: Sequence[Match], players: dict[int, Player]) -> None:
    """Take back what `apply_result` did.

    Elo changes are added up first. Going match by match could hit the floor halfway, and then
    the order of the matches would change the outcome.
    """
    total_changes: Counter[int] = Counter()
    negative_allowed: set[int] = set()

    for match in matches:
        for spot in match.players:
            total_changes[spot.user_id] += spot.elo_change
            spot.elo_change = 0

            if match.negative_elo:
                negative_allowed.add(spot.user_id)

        revert_records(match, players)

    for user_id, player in players.items():
        player.elo = undo_change(
            player.elo, total_changes[user_id], allow_negative=user_id in negative_allowed
        )


def revert_records(match: Match, players: dict[int, Player]) -> None:
    """Take back the win or loss everyone got."""
    for spot in match.players:
        player = players.get(spot.user_id)

        if player is None:
            continue

        if spot.team is match.winner:
            player.wins = max(player.wins - 1, 0)
        else:
            player.losses = max(player.losses - 1, 0)
