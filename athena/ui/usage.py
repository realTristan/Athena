"""How to use a command, built from the command itself."""

from typing import Any

from discord.ext import commands

from athena.context import GuildContext
from athena.ui.embeds import info_embed

AnyCommand = commands.Command[Any, ..., Any]


def command_usage(command: AnyCommand, prefix: str) -> str:
    """For example `=ban <user> <length> [reason]`."""
    return f"{prefix}{command.qualified_name} {command.signature}".rstrip()


def usage_line(command: AnyCommand, prefix: str) -> str:
    return f"`{command_usage(command, prefix)}` {command.description}"


async def send_group_usage(ctx: GuildContext) -> None:
    """Reply to a bare group, such as `=lobby`, with the commands inside it."""
    if not isinstance(ctx.command, commands.Group):
        return

    subcommands = sorted(ctx.command.commands, key=lambda command: command.name)
    lines = [usage_line(command, ctx.bot.prefix) for command in subcommands]

    await ctx.send(embed=info_embed("\n".join(lines)))
