"""Nickname and role updates, with stand-ins for Discord's objects."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from athena.database.models import EloRole, Player
from athena.members import (
    drop_from_games,
    give_role,
    sync_players,
    take_role,
    update_elo_roles,
    update_nickname,
)

GUILD_ID = 1
USER_ID = 10
LOW_ROLE = 100
HIGH_ROLE = 200
MISSING_ROLE = 300


def refused() -> discord.Forbidden:
    return discord.Forbidden(MagicMock(status=403, reason="Forbidden"), "Missing Permissions")


def make_role(role_id: int) -> Any:
    return SimpleNamespace(id=role_id)


def make_member(*, nick: str | None = None, roles: tuple[int, ...] = ()) -> Any:
    guild_roles = {role_id: make_role(role_id) for role_id in (LOW_ROLE, HIGH_ROLE)}

    return SimpleNamespace(
        id=USER_ID,
        nick=nick,
        roles=[guild_roles[role_id] for role_id in roles],
        guild=SimpleNamespace(id=GUILD_ID, get_role=guild_roles.get),
        edit=AsyncMock(),
        add_roles=AsyncMock(),
        remove_roles=AsyncMock(),
    )


def make_player(*, user_id: int = USER_ID, elo: int = 5) -> Player:
    return Player(guild_id=GUILD_ID, user_id=user_id, name="Sam", elo=elo)


def role_ids(calls: AsyncMock) -> list[int]:
    return [call.args[0].id for call in calls.await_args_list]


async def test_nickname_changes_with_elo() -> None:
    member = make_member(nick="Sam [0]")
    await update_nickname(member, make_player())

    member.edit.assert_awaited_once_with(nick="Sam [5]")


async def test_correct_nickname_is_left_alone() -> None:
    member = make_member(nick="Sam [5]")
    await update_nickname(member, make_player())

    member.edit.assert_not_awaited()


@pytest.mark.parametrize(
    ("elo", "given", "taken"),
    [
        (99, [], [LOW_ROLE]),
        (100, [], []),
        (200, [HIGH_ROLE], []),
    ],
)
async def test_elo_roles(elo: int, given: list[int], taken: list[int]) -> None:
    member = make_member(roles=(LOW_ROLE,))
    elo_roles = [
        EloRole(guild_id=GUILD_ID, role_id=LOW_ROLE, elo_level=100),
        EloRole(guild_id=GUILD_ID, role_id=HIGH_ROLE, elo_level=200),
        EloRole(guild_id=GUILD_ID, role_id=MISSING_ROLE, elo_level=0),
    ]

    await update_elo_roles(member, elo, elo_roles)

    assert role_ids(member.add_roles) == given
    assert role_ids(member.remove_roles) == taken


async def test_discord_refusing_is_not_an_error() -> None:
    member = make_member(roles=(LOW_ROLE,))
    member.edit.side_effect = refused()
    member.add_roles.side_effect = refused()
    member.remove_roles.side_effect = refused()

    await update_nickname(member, make_player())
    await give_role(member, HIGH_ROLE)
    await take_role(member, LOW_ROLE)

    member.edit.assert_awaited_once()
    member.add_roles.assert_awaited_once()
    member.remove_roles.assert_awaited_once()


async def test_sync_skips_people_who_left() -> None:
    member = make_member()
    guild: Any = SimpleNamespace(id=GUILD_ID, get_member={USER_ID: member}.get)
    elo_role = EloRole(guild_id=GUILD_ID, role_id=LOW_ROLE, elo_level=0)
    services: Any = SimpleNamespace(
        guilds=SimpleNamespace(elo_roles=AsyncMock(return_value=[elo_role]))
    )

    await sync_players(services, guild, [make_player(user_id=99), make_player()])

    member.edit.assert_awaited_once_with(nick="Sam [5]")
    assert role_ids(member.add_roles) == [LOW_ROLE]


async def test_drop_from_games_covers_queues_and_parties() -> None:
    services: Any = SimpleNamespace(
        queues=SimpleNamespace(drop_player=AsyncMock()),
        parties=SimpleNamespace(drop_player=AsyncMock()),
    )

    await drop_from_games(services, GUILD_ID, USER_ID)

    services.queues.drop_player.assert_awaited_once_with(GUILD_ID, USER_ID)
    services.parties.drop_player.assert_awaited_once_with(GUILD_ID, USER_ID)
