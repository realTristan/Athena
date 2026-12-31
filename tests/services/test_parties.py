import pytest

from athena.domain.parties import ALREADY_IN_PARTY
from athena.errors import AthenaError
from athena.services.container import Services
from athena.services.lobbies import NOT_A_LOBBY, LobbyNumbers
from athena.services.parties import PARTY_GONE
from tests.services.helpers import (
    EVERYONE,
    GUILD,
    LOBBY,
    MISSING,
    OTHER_GUILD,
    create_lobby,
    register,
    run_together,
)

LEADER = 1
MEMBER = 2


@pytest.fixture
async def party(services: Services) -> Services:
    """A lobby for parties of two, and a party with two people in it."""
    await register(services, EVERYONE)
    await create_lobby(services, party_size=2)
    await services.parties.create(GUILD, LEADER)
    await services.parties.accept_invite(GUILD, LOBBY, leader_id=LEADER, user_id=MEMBER)

    return services


async def test_accepting_shows_the_party_size(party: Services) -> None:
    await party.parties.kick(GUILD, leader_id=LEADER, user_id=MEMBER)
    await party.parties.check_invite(GUILD, LOBBY, leader_id=LEADER, user_id=3)
    joined, max_size = await party.parties.accept_invite(GUILD, LOBBY, leader_id=LEADER, user_id=3)

    assert joined.members == [LEADER, 3]
    assert max_size == 2


async def test_only_one_invite_gets_the_last_spot(party: Services) -> None:
    await party.parties.leave(GUILD, MEMBER)
    worked, refused = await run_together(
        *(
            party.parties.accept_invite(GUILD, LOBBY, leader_id=LEADER, user_id=user_id)
            for user_id in (2, 3, 4)
        )
    )

    assert len(worked) == 1
    assert {error.message for error in refused} == {"The party's full (2/2)."}


async def test_old_invites_are_checked_again(party: Services) -> None:
    await party.parties.create(GUILD, 3)

    with pytest.raises(AthenaError, match=ALREADY_IN_PARTY):
        await party.parties.accept_invite(GUILD, LOBBY, leader_id=3, user_id=MEMBER)

    await party.parties.leave(GUILD, 3)

    with pytest.raises(AthenaError, match=PARTY_GONE):
        await party.parties.accept_invite(GUILD, LOBBY, leader_id=3, user_id=4)


async def test_invites_need_a_lobby(party: Services) -> None:
    with pytest.raises(AthenaError, match=NOT_A_LOBBY):
        await party.parties.check_invite(GUILD, MISSING, leader_id=LEADER, user_id=3)


async def test_parties_are_per_guild(party: Services) -> None:
    with pytest.raises(AthenaError, match="<@1> isn't in a party"):
        party.parties.show(OTHER_GUILD, LEADER)

    await party.parties.create(OTHER_GUILD, MEMBER)

    assert party.parties.show(GUILD, MEMBER).leader == LEADER


async def test_drop_player(party: Services) -> None:
    await party.parties.drop_player(GUILD, MISSING)
    await party.parties.drop_player(GUILD, MEMBER)
    assert party.parties.show(GUILD, LEADER).members == [LEADER]

    await party.parties.drop_player(GUILD, LEADER)

    with pytest.raises(AthenaError, match="<@1> isn't in a party"):
        party.parties.show(GUILD, LEADER)


async def test_party_queues_together(party: Services) -> None:
    update = await party.queues.join(GUILD, LOBBY, LEADER)

    assert update.queue.waiting == [LEADER, MEMBER]


async def test_only_the_leader_can_queue(party: Services) -> None:
    with pytest.raises(AthenaError, match="Only your party leader"):
        await party.queues.join(GUILD, LOBBY, MEMBER)


async def test_party_can_be_too_big_for_another_lobby(party: Services) -> None:
    await party.lobbies.update_numbers(GUILD, LOBBY, LobbyNumbers(4, 1, 5, 2))

    with pytest.raises(AthenaError, match="parties of up to 1"):
        await party.queues.join(GUILD, LOBBY, LEADER)


async def test_party_joins_all_or_nothing(party: Services) -> None:
    """One member who can't play, or too little room, keeps the whole party out."""
    await party.players.unregister(GUILD, MEMBER)

    with pytest.raises(AthenaError, match="<@2> isn't registered"):
        await party.queues.join(GUILD, LOBBY, LEADER)

    await register(party, [MEMBER, 5])

    for user_id in (3, 4, 5):
        await party.queues.join(GUILD, LOBBY, user_id)

    with pytest.raises(AthenaError, match="1 left"):
        await party.queues.join(GUILD, LOBBY, LEADER)

    shown = await party.queues.show(GUILD, LOBBY)
    assert shown.queue.waiting == [3, 4, 5]
