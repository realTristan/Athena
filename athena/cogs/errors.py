"""One place that turns errors into replies."""

import difflib
import logging

import discord
from discord import app_commands
from discord.ext import commands

from athena.bot import AthenaBot
from athena.context import GuildContext
from athena.discord_errors import DISCORD_ERRORS
from athena.errors import AthenaError
from athena.ui.embeds import error_embed
from athena.ui.interaction_errors import SERVER_ONLY, UNEXPECTED_ERROR, reply_to_error
from athena.ui.usage import command_usage

logger = logging.getLogger(__name__)

# discord.py wraps the real error in these, sometimes more than once.
WRAPPERS = (
    commands.CheckFailure,
    commands.CommandInvokeError,
    commands.ConversionError,
    commands.HybridCommandError,
    app_commands.CommandInvokeError,
    app_commands.TransformerError,
)

OUTDATED_COMMAND = "That command just changed. Restart Discord, then try again."
BAD_ARGUMENT = "One of those didn't work. If it's a player, they might've left."

FIXED_MESSAGES: dict[type[BaseException], str] = {
    commands.MemberNotFound: "I can't find that user in this server.",
    commands.UserNotFound: "I can't find that user.",
    commands.RoleNotFound: "I can't find that role.",
    commands.ChannelNotFound: "I can't find that channel.",
    commands.NoPrivateMessage: SERVER_ONLY,
    app_commands.TransformerError: BAD_ARGUMENT,
    app_commands.CommandSignatureMismatch: OUTDATED_COMMAND,
    app_commands.CommandNotFound: OUTDATED_COMMAND,
}

MAX_SUGGESTIONS = 3
SUGGESTION_SIMILARITY = 0.7


def unwrap(error: BaseException) -> BaseException:
    """Find the error that really happened."""
    while isinstance(error, WRAPPERS) and error.__cause__ is not None:
        error = error.__cause__

    return error


def range_message(error: commands.RangeError) -> str:
    if error.maximum is None:
        return f"That has to be at least {error.minimum:,}."

    if error.minimum is None:
        return f"That can't be more than {error.maximum:,}."

    return f"That has to be from {error.minimum:,} to {error.maximum:,}."


def usage_message(error: commands.UserInputError, usage: str) -> str:
    problem = "I couldn't read that."

    if isinstance(error, commands.MissingRequiredArgument):
        problem = f"You left out the {error.param.displayed_name or error.param.name}."

    return f"{problem} Use it like this: `{usage}`"


def friendly_message(error: BaseException, usage: str) -> str | None:
    """What to tell the user, or None if they couldn't have caused it."""
    if isinstance(error, AthenaError):
        return error.message

    if isinstance(error, commands.CommandOnCooldown):
        return f"Slow down. Try again in {error.retry_after:.1f} seconds."

    if isinstance(error, commands.RangeError):
        return range_message(error)

    if type(error) in FIXED_MESSAGES:
        return FIXED_MESSAGES[type(error)]

    if isinstance(error, commands.UserInputError):
        return usage_message(error, usage)

    return None


class ErrorsCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.bot.tree.error(self.on_slash_error)

    @commands.Cog.listener()
    async def on_command_error(self, ctx: GuildContext, error: commands.CommandError) -> None:
        if isinstance(error, commands.CommandNotFound):
            await self._suggest_commands(ctx)
            return

        cause = unwrap(error)
        usage = command_usage(ctx.command, self.bot.prefix) if ctx.command else ""
        message = friendly_message(cause, usage)

        if message is None:
            logger.error("The %s command failed.", ctx.command, exc_info=cause)
            message = UNEXPECTED_ERROR

        await self._reply(ctx, message)

    async def on_slash_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        """Errors from before a slash command starts, which never reach `on_command_error`."""
        cause = unwrap(error)

        if type(cause) in FIXED_MESSAGES:
            cause = AthenaError(FIXED_MESSAGES[type(cause)])

        if isinstance(cause, Exception):
            await reply_to_error(interaction, cause)

    async def _suggest_commands(self, ctx: GuildContext) -> None:
        """Help with typos, and stay quiet for messages that just happen to start the same way."""
        names = [command.name for command in self.bot.commands]
        matches = difflib.get_close_matches(
            (ctx.invoked_with or "").lower(),
            names,
            n=MAX_SUGGESTIONS,
            cutoff=SUGGESTION_SIMILARITY,
        )

        if not matches:
            return

        suggestions = " or ".join(f"`{self.bot.prefix}{name}`" for name in matches)
        await self._reply(ctx, f"That's not a command. Did you mean {suggestions}?")

    async def _reply(self, ctx: GuildContext, message: str) -> None:
        try:
            await ctx.send(embed=error_embed(message), ephemeral=True)
        except DISCORD_ERRORS as error:
            logger.info("Couldn't reply with an error: %s", error)


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(ErrorsCog(bot))
