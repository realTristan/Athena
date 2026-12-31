"""Starting and stopping, without connecting to Discord."""

from unittest.mock import AsyncMock

import pytest

from athena.bot import EXTENSIONS, AthenaBot
from athena.config import Config
from tests.conftest import TEST_DATABASE_URL, check_safe_to_wipe


async def test_startup_makes_the_tables_and_loads_everything(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    check_safe_to_wipe(TEST_DATABASE_URL)
    bot = AthenaBot(Config(discord_token="not-a-real-token", database_url=TEST_DATABASE_URL))
    monkeypatch.setattr(bot.tree, "sync", AsyncMock(return_value=[]))
    await bot.database.drop_tables()

    await bot.setup_hook()

    assert set(bot.extensions) == set(EXTENSIONS)
    assert await bot.services.players.leaderboard(1) == []

    await bot.database.drop_tables()
    await bot.close()
    assert bot.is_closed()
