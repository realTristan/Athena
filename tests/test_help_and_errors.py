import logging
from unittest.mock import AsyncMock, MagicMock

import pytest
from discord import app_commands
from discord.ext import commands

from athena.bot import AthenaBot
from athena.cogs.errors import (
    OUTDATED_COMMAND,
    ErrorsCog,
    friendly_message,
    unwrap,
)
from athena.cogs.help import MAX_DESCRIPTION_LENGTH, HelpView, build_pages, split_lines
from athena.errors import AthenaError
from athena.services.container import Services
from athena.ui.interaction_errors import SERVER_ONLY, UNEXPECTED_ERROR
from tests.bot_runner import run_prefix, run_slash
from tests.fakes import (
    http_error,
    make_context,
    make_guild,
    make_interaction,
    make_member,
    sent_embed,
)

USAGE = "=ban <user>"


@pytest.fixture
def player() -> MagicMock:
    return make_member(make_guild(), 1)


@pytest.fixture
def server_admin() -> MagicMock:
    return make_member(make_guild(), 2, administrator=True)


@pytest.fixture
def errors_cog(bot: AthenaBot) -> ErrorsCog:
    return ErrorsCog(bot)


def range_error(minimum: int | None, maximum: int | None) -> commands.RangeError:
    return commands.RangeError(0, minimum=minimum, maximum=maximum)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (AthenaError("Nope."), "Nope."),
        (commands.MemberNotFound("x"), "I can't find that user in this server."),
        (commands.UserNotFound("x"), "I can't find that user."),
        (commands.RoleNotFound("x"), "I can't find that role."),
        (commands.ChannelNotFound("x"), "I can't find that channel."),
        (commands.NoPrivateMessage(), SERVER_ONLY),
        (range_error(1, 2_000), "That has to be from 1 to 2,000."),
        (range_error(1, None), "That has to be at least 1."),
        (range_error(None, 5), "That can't be more than 5."),
        (commands.BadArgument("secret"), f"I couldn't read that. Use it like this: `{USAGE}`"),
        (commands.TooManyArguments(), f"I couldn't read that. Use it like this: `{USAGE}`"),
        (ValueError("secret"), None),
    ],
)
def test_friendly_message(error: Exception, expected: str | None) -> None:
    assert friendly_message(error, USAGE) == expected


def test_unwrap_goes_through_every_layer() -> None:
    cause = ValueError("the real problem")
    invoke_error = app_commands.CommandInvokeError(MagicMock(), cause)
    invoke_error.__cause__ = cause
    hybrid_error = commands.HybridCommandError(invoke_error)
    hybrid_error.__cause__ = invoke_error

    assert unwrap(hybrid_error) is cause


async def test_denied_command_says_why(bot: AthenaBot, player: MagicMock) -> None:
    send = await run_prefix(bot, player, "=modrole show")

    send.assert_awaited_once()
    assert "Administrator" in (sent_embed(send).description or "")
    assert send.await_args is not None
    assert send.await_args.kwargs["ephemeral"] is True


async def test_denied_slash_command_says_why(bot: AthenaBot) -> None:
    show = {"name": "show", "type": 1, "options": []}
    send = await run_slash(bot, 1, {"name": "modrole", "options": [show]})

    send.assert_awaited_once()
    assert "Administrator" in (sent_embed(send).description or "")


async def test_slash_command_shows_service_errors(bot: AthenaBot) -> None:
    send = await run_slash(bot, 1, {"name": "stats", "options": []})

    assert sent_embed(send).description == "<@1> isn't registered."


async def test_missing_argument_shows_usage(bot: AthenaBot, server_admin: MagicMock) -> None:
    send = await run_prefix(bot, server_admin, "=ban")

    expected = "You left out the user. Use it like this: `=ban <user> <length> [reason]`"
    assert sent_embed(send).description == expected


async def test_cooldown(bot: AthenaBot, player: MagicMock) -> None:
    await run_prefix(bot, player, "=help")
    send = await run_prefix(bot, player, "=help")

    assert (sent_embed(send).description or "").startswith("Slow down.")


async def test_win_refuses_leftover_text(bot: AthenaBot, server_admin: MagicMock) -> None:
    """Otherwise everyone after the typo would be skipped."""
    server_admin.guild.query_members = AsyncMock(return_value=[])

    send = await run_prefix(bot, server_admin, "=win typo")

    assert "=win <users...>" in (sent_embed(send).description or "")


@pytest.mark.parametrize("text", ["===", "=)", "=D", "=", "=10", "=lol"])
async def test_chat_is_not_answered(bot: AthenaBot, player: MagicMock, text: str) -> None:
    send = await run_prefix(bot, player, text)

    send.assert_not_awaited()


async def test_typo_gets_a_suggestion(bot: AthenaBot, player: MagicMock) -> None:
    send = await run_prefix(bot, player, "=Leaderbord")

    assert "`=leaderboard`" in (sent_embed(send).description or "")


async def test_unexpected_errors_are_logged_but_not_shown(
    errors_cog: ErrorsCog,
    services: Services,
    player: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ctx = make_context(services, player)
    ctx.command = errors_cog.bot.get_command("help")
    cause = ValueError("database password")
    error = commands.CommandInvokeError(cause)
    error.__cause__ = cause

    with caplog.at_level(logging.ERROR):
        await errors_cog.on_command_error(ctx, error)

    assert sent_embed(ctx.send).description == UNEXPECTED_ERROR
    assert "database password" in caplog.text


async def test_failing_to_reply_does_not_crash(
    errors_cog: ErrorsCog, services: Services, player: MagicMock
) -> None:
    ctx = make_context(services, player)
    ctx.command = None
    ctx.send = AsyncMock(side_effect=http_error())

    await errors_cog.on_command_error(ctx, commands.NoPrivateMessage())

    ctx.send.assert_awaited_once()


async def test_outdated_slash_command(
    bot: AthenaBot, services: Services, player: MagicMock
) -> None:
    interaction = make_interaction(services, player)

    await bot.tree.on_error(interaction, app_commands.CommandNotFound("old", []))

    assert sent_embed(interaction.response.send_message).description == OUTDATED_COMMAND


async def test_help_lists_every_command_once(bot: AthenaBot) -> None:
    pages = build_pages(bot.walk_commands(), "=")
    text = "\n".join(page.text for page in pages)

    assert [page.title for page in pages] == ["Player", "Mod", "Admin"]
    assert all(len(page.text) <= MAX_DESCRIPTION_LENGTH for page in pages)

    for command in bot.walk_commands():
        is_bare_group = isinstance(command, commands.HybridGroup) and command.fallback is None
        usage = f"`={command.qualified_name} {command.signature}".rstrip() + "`"

        assert text.count(usage) == (0 if is_bare_group else 1), usage


async def test_new_commands_show_up_in_help(bot: AthenaBot) -> None:
    @commands.hybrid_command(description="Do something new")
    async def brandnew(ctx: commands.Context[AthenaBot]) -> None:
        pass

    bot.add_command(brandnew)
    [player_page, *_] = build_pages(bot.walk_commands(), "=")

    assert "`=brandnew` Do something new" in player_page.text


async def test_help_shows_aliases(bot: AthenaBot) -> None:
    text = "\n".join(page.text for page in build_pages(bot.walk_commands(), "="))

    assert "`=join` (or `=j`) Join the queue" in text
    assert "(or `=lobby del`, `=lobby remove`)" in text


async def test_several_suggestions(bot: AthenaBot, player: MagicMock) -> None:
    send = await run_prefix(bot, player, "=ddmap")

    expected = "That's not a command. Did you mean `=addmap` or `=delmap`?"
    assert sent_embed(send).description == expected


def test_long_help_is_split() -> None:
    texts = split_lines(["x" * 100] * 100)

    assert len(texts) == 3
    assert all(len(text) <= MAX_DESCRIPTION_LENGTH for text in texts)


async def test_picking_a_help_page(bot: AthenaBot, services: Services, player: MagicMock) -> None:
    view = HelpView(build_pages(bot.walk_commands(), "="))
    interaction = make_interaction(services, player)
    view.choose_page._values = ["Mod"]

    await view.choose_page.callback(interaction)

    embed = sent_embed(interaction.response.edit_message)
    assert "Mod" in (embed.title or "")
    assert "=ban" in (embed.description or "")


async def test_help_and_group_usage(bot: AthenaBot, player: MagicMock) -> None:
    help_reply = await run_prefix(bot, player, "=help")
    bot._cooldowns._cache.clear()
    group_reply = await run_prefix(bot, player, "=lobby")

    assert "=join" in (sent_embed(help_reply).description or "")
    assert "=lobby add" in (sent_embed(group_reply).description or "")
