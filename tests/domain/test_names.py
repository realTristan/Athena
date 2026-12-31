import pytest

from athena.constants import MAX_ELO, MAX_MAP_NAME_LENGTH, MAX_NAME_LENGTH, MAX_NICKNAME_LENGTH
from athena.domain.names import (
    clean_map_name,
    clean_player_name,
    default_player_name,
    find_name,
    mention,
    nickname_for,
    search_name,
)
from athena.errors import AthenaError


def test_clean_name_collapses_whitespace() -> None:
    assert clean_player_name("  two \n\t words ") == "two words"


@pytest.mark.parametrize("name", ["", "   ", "\n\t"])
def test_empty_names_are_refused(name: str) -> None:
    with pytest.raises(AthenaError, match="can't be empty"):
        clean_player_name(name)


def test_name_length_limits() -> None:
    longest_name = "a" * MAX_NAME_LENGTH
    longest_map = "a" * MAX_MAP_NAME_LENGTH

    assert clean_player_name(f" {longest_name} ") == longest_name
    assert clean_map_name(longest_map) == longest_map

    with pytest.raises(AthenaError, match=f"longer than {MAX_NAME_LENGTH}"):
        clean_player_name(longest_name + "a")

    with pytest.raises(AthenaError, match=f"map name can't be longer than {MAX_MAP_NAME_LENGTH}"):
        clean_map_name(longest_map + "a")


@pytest.mark.parametrize(
    ("display_name", "expected"),
    [
        ("Sam", "Sam"),
        ("   ", "Player"),
        ("a" * 32, "a" * MAX_NAME_LENGTH),
        ("a" * (MAX_NAME_LENGTH - 1) + " b", "a" * (MAX_NAME_LENGTH - 1)),
    ],
)
def test_default_name_is_always_valid(display_name: str, expected: str) -> None:
    name = default_player_name(display_name)

    assert name == expected
    assert clean_player_name(name) == name


@pytest.mark.parametrize(
    ("wanted", "expected"),
    [("dust ii", "Dust II"), ("  DUST   II ", "Dust II"), ("dust", None), ("", None)],
)
def test_find_name_ignores_case_and_spacing(wanted: str, expected: str | None) -> None:
    assert find_name(wanted, ["Mirage", "Dust II"]) == expected


def test_mention() -> None:
    assert mention(42) == "<@42>"


def test_nickname_shows_name_and_elo() -> None:
    assert nickname_for("Sam", -3) == "Sam [-3]"


@pytest.mark.parametrize("elo", [0, MAX_ELO, -MAX_ELO, -(2**31)])
def test_nickname_fits_and_keeps_the_elo(elo: int) -> None:
    nickname = nickname_for("a" * MAX_NAME_LENGTH, elo)

    assert len(nickname) <= MAX_NICKNAME_LENGTH
    assert nickname.endswith(f"a [{elo}]")


def test_cut_nickname_has_no_double_space() -> None:
    assert nickname_for("a" * 21 + " bc", MAX_ELO) == "a" * 21 + f" [{MAX_ELO}]"


@pytest.mark.parametrize(
    ("wanted", "found"),
    [("hav", "Haven"), ("BANK", "Bank"), ("ba", None), ("nope", None), ("", None)],
)
def test_search_name(wanted: str, found: str | None) -> None:
    assert search_name(wanted, ["Haven", "Bank", "Bank Night"]) == found


def test_quotes_around_a_name_are_dropped() -> None:
    assert clean_player_name('"Big  Bob"') == "Big Bob"
