from unittest.mock import AsyncMock, MagicMock, PropertyMock

import pytest
from discord.ext import commands

from athena.cogs.events import EventsCog, presence_text
from athena.errors import AthenaError
from athena.services.container import Services
from tests.fakes import GUILD_ID, LOBBY_ID, add_channel, make_bot, make_guild, make_role

USER_ID = 1


@pytest.fixture
def cog(services: Services) -> EventsCog:
    return EventsCog(make_bot(services))


@pytest.mark.parametrize(
    ("count", "expected"), [(0, "0 servers"), (1, "1 server"), (1_200, "1,200 servers")]
)
def test_presence_text(count: int, expected: str) -> None:
    assert presence_text(count) == expected


async def test_presence_follows_the_server_count(cog: EventsCog) -> None:
    guild = make_guild()
    bot = MagicMock(spec=commands.Bot, change_presence=AsyncMock())
    type(bot).guilds = PropertyMock(return_value=[guild])
    cog.bot = bot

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
