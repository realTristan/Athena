import pytest

from athena.domain.parties import (
    ALREADY_IN_PARTY,
    CANNOT_INVITE_YOURSELF,
    CANNOT_KICK_YOURSELF,
    NOT_IN_PARTY,
    NOT_PARTY_LEADER,
    PLAYER_ALREADY_IN_PARTY,
    PLAYER_NOT_IN_PARTY,
    PartyBook,
)
from athena.errors import AthenaError

LEADER = 1
MEMBER = 2
OUTSIDER = 3
MAX_SIZE = 3


@pytest.fixture
def book() -> PartyBook:
    """One party, with a leader and a member."""
    party_book = PartyBook()
    party_book.create(LEADER)
    party_book.add(LEADER, MEMBER, MAX_SIZE)

    return party_book


@pytest.mark.parametrize("user_id", [LEADER, MEMBER])
def test_only_one_party_each(book: PartyBook, user_id: int) -> None:
    with pytest.raises(AthenaError, match=ALREADY_IN_PARTY):
        book.create(user_id)


@pytest.mark.parametrize(
    ("leader_id", "user_id", "message"),
    [
        (LEADER, LEADER, CANNOT_INVITE_YOURSELF),
        (MEMBER, OUTSIDER, NOT_PARTY_LEADER),
        (OUTSIDER, 4, NOT_PARTY_LEADER),
        (LEADER, MEMBER, PLAYER_ALREADY_IN_PARTY),
    ],
)
def test_refused_invites(book: PartyBook, leader_id: int, user_id: int, message: str) -> None:
    with pytest.raises(AthenaError, match=message):
        book.add(leader_id, user_id, MAX_SIZE)


def test_members_of_another_party_cannot_be_invited(book: PartyBook) -> None:
    book.create(OUTSIDER)

    with pytest.raises(AthenaError, match=PLAYER_ALREADY_IN_PARTY):
        book.add(LEADER, OUTSIDER, MAX_SIZE)


def test_full_party(book: PartyBook) -> None:
    book.add(LEADER, OUTSIDER, MAX_SIZE)

    with pytest.raises(AthenaError, match=r"full \(3/3\)"):
        book.add(LEADER, 4, MAX_SIZE)


def test_member_leaving_keeps_the_party(book: PartyBook) -> None:
    assert book.leave(MEMBER) is False
    assert book.led_by(LEADER).members == [LEADER]


def test_leader_leaving_disbands_the_party(book: PartyBook) -> None:
    assert book.leave(LEADER) is True
    assert book.find(MEMBER) is None

    with pytest.raises(AthenaError, match=NOT_IN_PARTY):
        book.leave(MEMBER)


def test_kick(book: PartyBook) -> None:
    party = book.kick(LEADER, MEMBER)

    assert party.members == [LEADER]
    assert book.find(MEMBER) is None


@pytest.mark.parametrize(
    ("leader_id", "user_id", "message"),
    [
        (MEMBER, LEADER, NOT_PARTY_LEADER),
        (LEADER, LEADER, CANNOT_KICK_YOURSELF),
        (LEADER, OUTSIDER, PLAYER_NOT_IN_PARTY),
    ],
)
def test_refused_kicks(book: PartyBook, leader_id: int, user_id: int, message: str) -> None:
    with pytest.raises(AthenaError, match=message):
        book.kick(leader_id, user_id)
