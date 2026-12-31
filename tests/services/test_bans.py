from datetime import UTC, datetime, timedelta

import pytest

from athena.constants import MAX_BAN_DAYS, MAX_BAN_REASON_LENGTH
from athena.database.models import Ban
from athena.errors import AthenaError
from athena.services import bans
from athena.services.bans import DEFAULT_REASON
from athena.services.container import Services
from tests.services.helpers import GUILD, LOBBY, OTHER_GUILD, run_together

MOD = 77
HOUR = timedelta(hours=1)
START = datetime(2030, 1, 1, 12, tzinfo=UTC).replace(tzinfo=None)


class Clock:
    """A clock the tests can move."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    test_clock = Clock()
    monkeypatch.setattr(bans, "utc_now", test_clock)

    return test_clock


async def ban(
    services: Services,
    user_id: int = 1,
    *,
    guild_id: int = GUILD,
    length: timedelta = HOUR,
    reason: str | None = None,
) -> Ban:
    return await services.bans.ban(guild_id, user_id, length=length, reason=reason, banned_by=MOD)


def test_utc_now_has_no_timezone() -> None:
    now = bans.utc_now()

    assert now.tzinfo is None
    assert abs(datetime.now(UTC).replace(tzinfo=None) - now) < timedelta(seconds=5)


async def test_ban_keeps_someone_out_of_the_queue(ready: Services) -> None:
    await ban(ready, reason="  Rage   quit ")

    with pytest.raises(
        AthenaError,
        match=r"<@1> is banned from the queue\. The ban ends <t:\d+:R>\. Reason: Rage quit",
    ):
        await ready.queues.join(GUILD, LOBBY, 1)

    await ready.bans.unban(GUILD, 1)
    update = await ready.queues.join(GUILD, LOBBY, 1)

    assert update.queue.waiting == [1]


async def test_ban_details(services: Services, clock: Clock) -> None:
    saved = await ban(services, length=timedelta(days=MAX_BAN_DAYS))

    assert saved.reason == DEFAULT_REASON
    assert saved.banned_by == MOD
    assert saved.expires_at == START + timedelta(days=MAX_BAN_DAYS)


async def test_expired_ban_is_no_ban(ready: Services, clock: Clock) -> None:
    await ban(ready)
    clock.now += HOUR

    with pytest.raises(AthenaError, match="isn't banned"):
        await ready.bans.unban(GUILD, 1)

    update = await ready.queues.join(GUILD, LOBBY, 1)
    assert update.queue.waiting == [1]


async def test_banning_again_after_expiry(services: Services, clock: Clock) -> None:
    await ban(services, reason="First")
    clock.now += HOUR
    second = await ban(services, reason="Second")

    assert second.reason == "Second"
    assert second.expires_at == START + HOUR * 2

    with pytest.raises(AthenaError, match="already banned"):
        await ban(services)


async def test_banning_twice_at_once(services: Services) -> None:
    worked, refused = await run_together(*(ban(services) for _ in range(4)))

    assert len(worked) == 1
    assert {error.message for error in refused} == {"<@1> is already banned."}


async def test_bans_are_per_guild(ready: Services) -> None:
    await ban(ready, guild_id=OTHER_GUILD)
    await ready.queues.join(GUILD, LOBBY, 1)

    with pytest.raises(AthenaError, match="isn't banned"):
        await ready.bans.unban(GUILD, 1)


async def test_ban_reason_limits(services: Services) -> None:
    longest = "'" * MAX_BAN_REASON_LENGTH

    with pytest.raises(AthenaError, match="reason can't be longer"):
        await ban(services, reason=longest + "'")

    assert (await ban(services, reason=longest)).reason == longest
