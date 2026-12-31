from unittest.mock import MagicMock

import pytest
from discord.ext import commands

from athena.access import (
    access_level,
    check_access,
    check_assignable,
    check_can_moderate,
    required_access,
)
from athena.bot import AthenaBot
from athena.database.models import GuildSettings
from athena.domain.enums import Access
from athena.errors import AthenaError
from athena.services.container import Services
from tests.fakes import GUILD_ID, make_guild, make_member, make_role

MOD_ROLE = 1
ADMIN_ROLE = 2

PLAYER_COMMANDS = {
    "elorole",
    "elorole list",
    "help",
    "join",
    "lastmatch",
    "leaderboard",
    "leave",
    "lobby",
    "lobby info",
    "lobby show",
    "maps",
    "match",
    "match show",
    "party",
    "party create",
    "party invite",
    "party kick",
    "party leave",
    "party show",
    "pick",
    "pickmap",
    "queue",
    "recent",
    "register",
    "rename",
    "stats",
}
MOD_COMMANDS = {
    "ban",
    "clear",
    "forcejoin",
    "forceleave",
    "forceregister",
    "forcerename",
    "lose",
    "match cancel",
    "match report",
    "match undo",
    "replace",
    "unban",
    "win",
}
ADMIN_COMMANDS = {
    "addmap",
    "delmap",
    "lobby add",
    "lobby delete",
    "lobby panel",
    "lobby settings",
    "reset",
    "reset all",
    "rollback",
    "set",
    "set elo",
    "set losses",
    "set wins",
    "settings",
    "unregister",
}
SERVER_ADMIN_COMMANDS = {
    "adminrole",
    "adminrole delete",
    "adminrole set",
    "adminrole show",
    "elorole add",
    "elorole delete",
    "modrole",
    "modrole delete",
    "modrole set",
    "modrole show",
    "regrole",
    "regrole delete",
    "regrole set",
    "regrole show",
}

EXPECTED_ACCESS = {
    **dict.fromkeys(PLAYER_COMMANDS, Access.PLAYER),
    **dict.fromkeys(MOD_COMMANDS, Access.MOD),
    **dict.fromkeys(ADMIN_COMMANDS, Access.ADMIN),
    **dict.fromkeys(SERVER_ADMIN_COMMANDS, Access.SERVER_ADMIN),
}

ALIASES = {
    "j": "join",
    "l": "leave",
    "q": "queue",
    "p": "pick",
    "team": "party",
    "reg": "register",
    "lb": "leaderboard",
    "lm": "lastmatch",
    "fj": "forcejoin",
    "fl": "forceleave",
    "sub": "replace",
    "swap": "replace",
    "fr": "forcerename",
    "removemap": "delmap",
    "deletemap": "delmap",
    "unreg": "unregister",
    "rb": "rollback",
    "options": "settings",
    "lobby create": "lobby add",
    "lobby del": "lobby delete",
    "lobby remove": "lobby delete",
    "lobby list": "lobby show",
    "lobby setting": "lobby settings",
    "lobby opts": "lobby settings",
    "lobby about": "lobby info",
    "set win": "set wins",
    "set lose": "set losses",
    "set loss": "set losses",
    "adminrole add": "adminrole set",
    "adminrole create": "adminrole set",
    "modrole add": "modrole set",
    "modrole create": "modrole set",
    "regrole add": "regrole set",
    "regrole create": "regrole set",
    "elorole show": "elorole list",
    "elorole del": "elorole delete",
    "elorole remove": "elorole delete",
}


async def test_every_command_has_the_expected_access(bot: AthenaBot) -> None:
    actual = {command.qualified_name: required_access(command) for command in bot.walk_commands()}

    assert actual == EXPECTED_ACCESS


async def test_every_command_checks_its_own_access(bot: AthenaBot) -> None:
    """Without `@requires` a command would quietly be open to everyone."""
    unchecked = [command.qualified_name for command in bot.walk_commands() if not command.checks]

    assert unchecked == []


async def test_aliases(bot: AthenaBot) -> None:
    for alias, name in ALIASES.items():
        command = bot.get_command(alias)

        assert command is not None, alias
        assert command.qualified_name == name


async def test_slash_commands_build(bot: AthenaBot) -> None:
    payloads = [command.to_dict(bot.tree) for command in bot.tree.get_commands()]

    assert {payload["name"] for payload in payloads} == {command.name for command in bot.commands}


async def test_descriptions_are_written(bot: AthenaBot) -> None:
    for command in bot.walk_commands():
        assert 0 < len(command.description) <= 100, command.qualified_name
        assert command.description[0].isupper(), command.qualified_name
        assert not command.description.endswith("."), command.qualified_name
        assert isinstance(command, commands.HybridCommand | commands.HybridGroup)


@pytest.mark.parametrize(
    ("role_ids", "administrator", "expected"),
    [
        ([], False, Access.PLAYER),
        ([99], False, Access.PLAYER),
        ([MOD_ROLE], False, Access.MOD),
        ([ADMIN_ROLE], False, Access.ADMIN),
        ([MOD_ROLE, ADMIN_ROLE], False, Access.ADMIN),
        ([], True, Access.SERVER_ADMIN),
    ],
)
def test_access_level(role_ids: list[int], administrator: bool, expected: Access) -> None:
    settings = GuildSettings(guild_id=GUILD_ID, mod_role_id=MOD_ROLE, admin_role_id=ADMIN_ROLE)
    roles = tuple(make_role(role_id) for role_id in role_ids)
    member = make_member(make_guild(), 1, roles=roles, administrator=administrator)

    assert access_level(member, settings) is expected


@pytest.mark.parametrize(
    ("administrator", "expected"), [(False, Access.PLAYER), (True, Access.SERVER_ADMIN)]
)
def test_access_level_before_any_role_is_set(administrator: bool, expected: Access) -> None:
    member = make_member(make_guild(), 1, roles=(make_role(5),), administrator=administrator)

    assert access_level(member, GuildSettings(guild_id=GUILD_ID)) is expected


async def test_check_access(services: Services) -> None:
    guild = make_guild()

    await check_access(services, make_member(guild, 1), Access.PLAYER)
    await check_access(services, make_member(guild, 2, administrator=True), Access.SERVER_ADMIN)

    with pytest.raises(AthenaError, match="mod role"):
        await check_access(services, make_member(guild, 1), Access.MOD)


async def test_check_can_moderate(services: Services) -> None:
    await services.guilds.update(GUILD_ID, mod_role_id=MOD_ROLE, admin_role_id=ADMIN_ROLE)
    guild = make_guild()
    mod = make_member(guild, 1, roles=(make_role(MOD_ROLE),))
    other_mod = make_member(guild, 2, roles=(make_role(MOD_ROLE),))
    admin = make_member(guild, 3, roles=(make_role(ADMIN_ROLE),))
    owner = make_member(guild, 4, administrator=True)
    player = make_member(guild, 5)
    robot = make_member(guild, 6, bot=True)
    guild.owner = owner

    await check_can_moderate(services, mod, player)
    await check_can_moderate(services, admin, mod)
    await check_can_moderate(services, owner, make_member(guild, 7, administrator=True))

    for author, target in ((mod, other_mod), (mod, admin), (admin, owner)):
        with pytest.raises(AthenaError, match="same access"):
            await check_can_moderate(services, author, target)

    with pytest.raises(AthenaError, match="yourself"):
        await check_can_moderate(services, mod, mod)

    with pytest.raises(AthenaError, match="Bots"):
        await check_can_moderate(services, mod, robot)


def ranked_role(guild: MagicMock, position: int) -> MagicMock:
    """A role that compares by its position, like the real ones."""
    role = make_role(position)
    role.guild = guild
    role.position = position
    role.managed = False
    role.is_default.return_value = position == 0
    role.__ge__ = lambda self, other: self.position >= other.position
    return role


def test_check_assignable() -> None:
    guild = make_guild()
    guild.me.top_role = ranked_role(guild, 5)
    author = make_member(guild, 1)
    author.top_role = ranked_role(guild, 3)
    owner = make_member(guild, 2)
    owner.top_role = ranked_role(guild, 1)
    guild.owner = owner

    check_assignable(ranked_role(guild, 2), author)
    check_assignable(ranked_role(guild, 4), owner)

    with pytest.raises(AthenaError, match="below your top role"):
        check_assignable(ranked_role(guild, 3), author)

    with pytest.raises(AthenaError, match="above mine"):
        check_assignable(ranked_role(guild, 6), owner)

    with pytest.raises(AthenaError, match="can't hand out"):
        check_assignable(ranked_role(guild, 0), owner)

    managed = ranked_role(guild, 1)
    managed.managed = True

    with pytest.raises(AthenaError, match="can't hand out"):
        check_assignable(managed, owner)
