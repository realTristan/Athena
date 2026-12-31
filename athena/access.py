"""Who's allowed to do what."""

from collections.abc import Callable
from typing import Any

import discord
from discord.ext import commands

from athena.context import GuildContext
from athena.database.models import GuildSettings
from athena.domain.enums import Access
from athena.errors import AthenaError
from athena.services.container import Services

ACCESS_ATTRIBUTE = "__athena_access__"

DENIED_MESSAGES = {
    Access.MOD: "You need the mod role to do that.",
    Access.ADMIN: "You need the admin role to do that.",
    Access.SERVER_ADMIN: "You need Discord's Administrator permission to do that.",
}

ROLE_NOT_NORMAL = "I can't hand out that role. Pick a normal one."
ROLE_ABOVE_YOURS = "Pick a role that's below your top role."
ROLE_ABOVE_MINE = "That role's above mine, so I can't give it out. Move my role up first."

CANNOT_MODERATE_YOURSELF = "You can't do that to yourself."
CANNOT_MODERATE_BOTS = "Bots can't queue in the first place."
CANNOT_MODERATE_EQUALS = "You can't do that to someone with the same access as you or higher."


def access_level(member: discord.Member, settings: GuildSettings) -> Access:
    """Discord administrators always have full access, even before any role is set."""
    if member.guild_permissions.administrator:
        return Access.SERVER_ADMIN

    role_ids = {role.id for role in member.roles}

    if settings.admin_role_id in role_ids:
        return Access.ADMIN

    if settings.mod_role_id in role_ids:
        return Access.MOD

    return Access.PLAYER


async def get_access(services: Services, member: discord.Member) -> Access:
    settings = await services.guilds.settings(member.guild.id)
    return access_level(member, settings)


async def check_access(services: Services, member: discord.Member, required: Access) -> None:
    if await get_access(services, member) < required:
        raise AthenaError(DENIED_MESSAGES[required])


def requires[T: Callable[..., Any]](required: Access) -> Callable[[T], T]:
    """Limit a command to an access level. Put it right above the command's function."""

    async def has_access(ctx: GuildContext) -> bool:
        try:
            await check_access(ctx.bot.services, ctx.author, required)
        except Exception as error:
            # discord.py only sends its own error types from a check to the error handler.
            raise commands.CheckFailure from error

        return True

    def decorate(callback: T) -> T:
        setattr(callback, ACCESS_ATTRIBUTE, required)
        return commands.check(has_access)(callback)

    return decorate


def required_access(command: commands.Command[Any, ..., Any]) -> Access:
    """The access level a command was given with `requires`."""
    access: Access = getattr(command.callback, ACCESS_ATTRIBUTE, Access.PLAYER)
    return access


def check_assignable(role: discord.Role, author: discord.Member) -> None:
    """Check that a role is safe to hand out automatically."""
    guild = role.guild

    if role.is_default() or role.managed:
        raise AthenaError(ROLE_NOT_NORMAL)

    if role >= author.top_role and author != guild.owner:
        raise AthenaError(ROLE_ABOVE_YOURS)

    if role >= guild.me.top_role:
        raise AthenaError(ROLE_ABOVE_MINE)


async def check_can_moderate(
    services: Services, author: discord.Member, target: discord.Member | discord.User
) -> None:
    """Stop mods from banning themselves, bots, or anyone at their own level or higher."""
    if target == author:
        raise AthenaError(CANNOT_MODERATE_YOURSELF)

    if target.bot:
        raise AthenaError(CANNOT_MODERATE_BOTS)

    if not isinstance(target, discord.Member) or author == author.guild.owner:
        return

    author_access = await get_access(services, author)
    target_access = await get_access(services, target)

    if target_access >= author_access or target == author.guild.owner:
        raise AthenaError(CANNOT_MODERATE_EQUALS)
