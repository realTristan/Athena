"""Runs real commands through a real bot that never connects to Discord."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord.ext import commands

from athena.bot import EXTENSIONS, AthenaBot
from athena.config import Config
from tests.fakes import GUILD_ID, LOBBY_ID, add_channel

BOT_USER_ID = 999
SLASH_COMMAND = 2


@asynccontextmanager
async def offline_bot(database_url: str) -> AsyncIterator[AthenaBot]:
    config = Config(
        _env_file=None, discord_token="unused", database_url=database_url, command_prefix="="
    )

    async with AthenaBot(config) as bot:
        bot._connection.user = MagicMock(id=BOT_USER_ID)

        for extension in EXTENSIONS:
            await bot.load_extension(extension)

        yield bot


async def finish_events() -> None:
    """Wait for the error listener, which discord.py runs in its own task."""
    others = asyncio.all_tasks() - {asyncio.current_task()}
    ours = [task for task in others if task.get_name().startswith(("discord.py", "CommandTree"))]
    await asyncio.gather(*ours)


@asynccontextmanager
async def captured_replies() -> AsyncIterator[AsyncMock]:
    with (
        patch.object(commands.Context, "send", new_callable=AsyncMock) as send,
        patch.object(commands.Context, "defer", new_callable=AsyncMock),
    ):
        yield send


async def run_prefix(bot: AthenaBot, author: MagicMock, text: str) -> AsyncMock:
    """Send a message like `=join`, and return the mock that caught the replies."""
    message = MagicMock(spec=discord.Message)
    message.content = text
    message.author = author
    message.guild = author.guild
    message.channel = author.guild.get_channel(LOBBY_ID) or add_channel(author.guild, LOBBY_ID)
    message.attachments = []
    message.reference = None

    async with captured_replies() as send:
        await bot.process_commands(message)
        await finish_events()

    return send


async def run_slash(bot: AthenaBot, user_id: int, data: dict[str, Any]) -> AsyncMock:
    """Send a slash command from someone without any roles."""
    payload = {
        "id": "1",
        "application_id": "1",
        "type": SLASH_COMMAND,
        "token": "unused",
        "version": 1,
        "guild_id": str(GUILD_ID),
        "channel": {"id": str(LOBBY_ID), "type": 0, "name": "lobby", "position": 0},
        "member": {
            "user": {
                "id": str(user_id),
                "username": "player",
                "discriminator": "0",
                "avatar": None,
            },
            "roles": [],
            "permissions": "0",
            "joined_at": None,
            "flags": 0,
        },
        "data": {"id": "1", "type": 1, **data},
        "attachment_size_limit": 0,
    }
    interaction = discord.Interaction(data=payload, state=bot._connection)

    async with captured_replies() as send:
        bot.tree._from_interaction(interaction)
        await finish_events()

    return send
