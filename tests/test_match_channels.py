"""Creating a match's channels when something goes wrong halfway."""

from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest

from athena.actions.match_channels import create_match_channels
from athena.actions.match_results import cancel_match
from athena.database.models import Match
from athena.domain.enums import MatchStatus
from athena.services.container import Services
from tests.fakes import (
    CATEGORY_ID,
    GUILD_ID,
    PLAYER_IDS,
    add_category,
    http_error,
    make_guild,
    make_lobby,
    queue_players,
)

MATCH_NUMBER = 1

DISCORD_FAILURES = [http_error(), aiohttp.ClientError(), TimeoutError()]


@pytest.fixture
def guild() -> MagicMock:
    return make_guild()


@pytest.fixture
async def match(services: Services) -> Match:
    await make_lobby(services)
    await queue_players(services, PLAYER_IDS)
    return await services.matches.get(GUILD_ID, MATCH_NUMBER)


def uncached_category(guild: MagicMock) -> MagicMock:
    """A category that Discord made, but that isn't in the cache yet."""
    category = MagicMock(spec=discord.CategoryChannel, id=CATEGORY_ID, channels=[])
    guild.create_category.return_value = category
    return category


async def test_category_is_deleted_if_it_cannot_be_stored(
    services: Services, guild: MagicMock, match: Match, monkeypatch: pytest.MonkeyPatch
) -> None:
    category = uncached_category(guild)
    monkeypatch.setattr(services.matches, "set_category", AsyncMock(side_effect=RuntimeError))

    with pytest.raises(RuntimeError):
        await create_match_channels(services, guild, match)

    category.delete.assert_awaited_once()
    guild.create_text_channel.assert_not_awaited()


async def test_uncached_channels_are_deleted_if_the_match_ended(
    services: Services, guild: MagicMock, match: Match
) -> None:
    category = uncached_category(guild)
    text_channel = MagicMock(spec=discord.TextChannel)
    voice_channels = [MagicMock(spec=discord.VoiceChannel) for _ in range(2)]

    async def cancel_meanwhile(*_args: object, **_kwargs: object) -> MagicMock:
        await cancel_match(services, guild, MATCH_NUMBER)
        return text_channel

    guild.create_text_channel.side_effect = cancel_meanwhile
    guild.create_voice_channel.side_effect = voice_channels

    await create_match_channels(services, guild, match)

    for channel in (category, text_channel, *voice_channels):
        channel.delete.assert_awaited_once()

    latest = await services.matches.get(GUILD_ID, MATCH_NUMBER)
    assert latest.category_id is None


@pytest.mark.parametrize("error", DISCORD_FAILURES)
async def test_failing_to_create_a_category_is_not_an_error(
    services: Services, guild: MagicMock, match: Match, error: Exception
) -> None:
    guild.create_category.side_effect = error

    await create_match_channels(services, guild, match)

    guild.create_text_channel.assert_not_awaited()


@pytest.mark.parametrize("error", DISCORD_FAILURES)
async def test_category_is_kept_if_a_channel_fails(
    services: Services, guild: MagicMock, match: Match, error: Exception
) -> None:
    category = uncached_category(guild)
    guild.create_voice_channel.side_effect = error

    await create_match_channels(services, guild, match)

    latest = await services.matches.get(GUILD_ID, MATCH_NUMBER)
    category.delete.assert_not_awaited()
    assert latest.category_id == CATEGORY_ID


@pytest.mark.parametrize("error", DISCORD_FAILURES)
async def test_match_still_ends_if_deleting_fails(
    services: Services, guild: MagicMock, match: Match, error: Exception
) -> None:
    await services.matches.set_category(match.id, CATEGORY_ID)
    add_category(guild).delete.side_effect = error

    await cancel_match(services, guild, MATCH_NUMBER)

    latest = await services.matches.get(GUILD_ID, MATCH_NUMBER)
    assert latest.status is MatchStatus.CANCELLED
    assert latest.category_id == CATEGORY_ID
