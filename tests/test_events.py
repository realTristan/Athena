from unittest.mock import AsyncMock, MagicMock, PropertyMock

import pytest
from discord.ext import commands

from athena.cogs.events import EventsCog, presence_text
from athena.errors import AthenaError
from athena.services.container import Services
from tests.fakes import (
    GUILD_ID,
    LOBBY_ID,
    add_channel,
    make_bot,
    make_guild,
    make_member,
    make_role,
)

USER_ID = 1
ROLE_ID = 7
GONE_ID = 8
OTHER_GUILD_ID = 101


@pytest.fixture
def cog(services: Services) -> EventsCog:
    return EventsCog(make_bot(services))


def connect(cog: EventsCog, *guilds: MagicMock) -> MagicMock:
    """Give the cog a bot that's in these servers."""
    bot = MagicMock(spec=commands.Bot, change_presence=AsyncMock())
    type(bot).guilds = PropertyMock(return_value=list(guilds))
    bot.get_guild.side_effect = {guild.id: guild for guild in guilds}.get
    cog.bot = bot
    return bot


def make_ready_guild(
    guild_id: int = GUILD_ID, *, unavailable: bool = False, chunked: bool = True
) -> MagicMock:
    """A server with one role, one channel and one member."""
    guild = make_guild(guild_id)
    guild.unavailable = unavailable
    guild.chunked = chunked
    guild.get_role.side_effect = {ROLE_ID: make_role(ROLE_ID)}.get
    add_channel(guild, LOBBY_ID)
    make_member(guild, USER_ID)
    return guild


async def store_things(services: Services) -> None:
    """Things that still exist in Discord, next to things that don't."""
    await services.guilds.update(
        GUILD_ID,
        register_role_id=GONE_ID,
        mod_role_id=ROLE_ID,
        register_channel_id=LOBBY_ID,
        match_log_channel_id=GONE_ID,
    )

    for role_id in (ROLE_ID, GONE_ID):
        await services.guilds.add_elo_role(GUILD_ID, role_id, 10)

    for channel_id in (LOBBY_ID, GONE_ID):
        await services.lobbies.create(GUILD_ID, channel_id)

    for user_id in (USER_ID, GONE_ID):
        await services.players.register(GUILD_ID, user_id, "Sam")

    await services.queues.join(GUILD_ID, LOBBY_ID, GONE_ID)


@pytest.mark.parametrize(
    ("count", "expected"), [(0, "0 servers"), (1, "1 server"), (1_200, "1,200 servers")]
)
def test_presence_text(count: int, expected: str) -> None:
    assert presence_text(count) == expected


async def test_presence_follows_the_server_count(cog: EventsCog) -> None:
    guild = make_guild()
    bot = connect(cog, guild)

    await cog.on_ready()
    await cog.on_guild_join(guild)
    await cog.on_guild_remove(guild)

    assert bot.change_presence.await_count == 3
    assert bot.change_presence.await_args.kwargs["activity"].name == "1 server"


async def test_leaving_deletes_the_player(cog: EventsCog, services: Services) -> None:
    await services.lobbies.create(GUILD_ID, LOBBY_ID)
    await services.players.register(GUILD_ID, USER_ID, "One")
    await services.queues.join(GUILD_ID, LOBBY_ID, USER_ID)
    await services.parties.create(GUILD_ID, USER_ID)
    payload = MagicMock(guild_id=GUILD_ID, user=MagicMock(id=USER_ID))

    await cog.on_raw_member_remove(payload)
    await cog.on_raw_member_remove(payload)

    update = await services.queues.show(GUILD_ID, LOBBY_ID)
    assert await services.players.find(GUILD_ID, USER_ID) is None
    assert update.queue.everyone == []

    with pytest.raises(AthenaError):
        services.parties.show(GUILD_ID, USER_ID)


async def test_deleted_role_is_forgotten(cog: EventsCog, services: Services) -> None:
    role = make_role(7)
    role.guild = make_guild()
    await services.guilds.update(GUILD_ID, mod_role_id=role.id)
    await services.guilds.add_elo_role(GUILD_ID, role.id, 10)

    await cog.on_guild_role_delete(role)

    settings = await services.guilds.settings(GUILD_ID)
    assert settings.mod_role_id is None
    assert await services.guilds.elo_roles(GUILD_ID) == []


async def test_deleted_channel_is_forgotten(cog: EventsCog, services: Services) -> None:
    channel = add_channel(make_guild(), LOBBY_ID)
    await services.lobbies.create(GUILD_ID, LOBBY_ID)
    await services.guilds.update(GUILD_ID, match_log_channel_id=LOBBY_ID)

    await cog.on_guild_channel_delete(channel)
    await cog.on_guild_channel_delete(channel)

    settings = await services.guilds.settings(GUILD_ID)
    assert settings.match_log_channel_id is None
    assert await services.lobbies.all(GUILD_ID) == []


async def test_ready_forgets_what_is_gone(cog: EventsCog, services: Services) -> None:
    await store_things(services)
    connect(cog, make_ready_guild())

    await cog.on_ready()
    await cog.on_ready()

    settings = await services.guilds.settings(GUILD_ID)
    assert (settings.register_role_id, settings.mod_role_id) == (None, ROLE_ID)
    assert (settings.register_channel_id, settings.match_log_channel_id) == (LOBBY_ID, None)

    elo_roles = await services.guilds.elo_roles(GUILD_ID)
    lobbies = await services.lobbies.all(GUILD_ID)
    update = await services.queues.show(GUILD_ID, LOBBY_ID)
    assert [elo_role.role_id for elo_role in elo_roles] == [ROLE_ID]
    assert [lobby.channel_id for lobby in lobbies] == [LOBBY_ID]
    assert await services.players.user_ids(GUILD_ID) == [USER_ID]
    assert update.queue.everyone == []


async def test_ready_skips_unavailable_servers(cog: EventsCog, services: Services) -> None:
    await store_things(services)
    connect(cog, make_ready_guild(unavailable=True))

    await cog.on_ready()

    settings = await services.guilds.settings(GUILD_ID)
    assert settings.match_log_channel_id == GONE_ID
    assert len(await services.lobbies.all(GUILD_ID)) == 2
    assert await services.players.find(GUILD_ID, GONE_ID) is not None


async def test_ready_keeps_players_if_members_are_missing(
    cog: EventsCog, services: Services
) -> None:
    await store_things(services)
    connect(cog, make_ready_guild(chunked=False))

    await cog.on_ready()

    assert len(await services.lobbies.all(GUILD_ID)) == 1
    assert await services.players.find(GUILD_ID, GONE_ID) is not None


async def test_ready_carries_on_after_a_server_fails(cog: EventsCog, services: Services) -> None:
    await store_things(services)
    await services.guilds.update(OTHER_GUILD_ID, mod_role_id=GONE_ID)
    broken = make_ready_guild(OTHER_GUILD_ID)
    broken.get_role.side_effect = RuntimeError
    connect(cog, broken, make_ready_guild())

    await cog.on_ready()

    assert len(await services.lobbies.all(GUILD_ID)) == 1
