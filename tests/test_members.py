"""Nickname and role updates, with stand-ins for Discord's objects."""

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest

from athena.actions.members import (
    drop_from_games,
    give_role,
    sync_players,
    take_role,
    update_elo_roles,
    update_nickname,
)
from athena.database.models import EloRole, Player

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


@pytest.mark.parametrize("error", [refused(), aiohttp.ClientError(), TimeoutError()])
async def test_discord_failing_is_not_an_error(error: Exception) -> None:
    member = make_member(roles=(LOW_ROLE,))
    member.edit.side_effect = error
    member.add_roles.side_effect = error
    member.remove_roles.side_effect = error

    await update_nickname(member, make_player())
    await give_role(member, HIGH_ROLE)
    await take_role(member, LOW_ROLE)

    member.edit.assert_awaited_once()
    member.add_roles.assert_awaited_once()
    member.remove_roles.assert_awaited_once()


def make_services(find: AsyncMock) -> Any:
    elo_role = EloRole(guild_id=GUILD_ID, role_id=LOW_ROLE, elo_level=0)

    return SimpleNamespace(
        guilds=SimpleNamespace(elo_roles=AsyncMock(return_value=[elo_role])),
        players=SimpleNamespace(find=find),
    )


def make_guild(member: Any) -> Any:
    return SimpleNamespace(id=GUILD_ID, get_member={USER_ID: member}.get)


async def test_sync_skips_people_who_left() -> None:
    member = make_member()
    services = make_services(AsyncMock(return_value=make_player()))

    await sync_players(services, make_guild(member), [make_player(user_id=99), make_player()])

    member.edit.assert_awaited_once_with(nick="Sam [5]")
    assert role_ids(member.add_roles) == [LOW_ROLE]


async def test_sync_uses_the_latest_stats() -> None:
    member = make_member()
    services = make_services(AsyncMock(return_value=make_player(elo=20)))

    await sync_players(services, make_guild(member), [make_player(elo=0)])

    member.edit.assert_awaited_once_with(nick="Sam [20]")


async def test_sync_skips_unregistered_players() -> None:
    member = make_member()
    services = make_services(AsyncMock(return_value=None))

    await sync_players(services, make_guild(member), [make_player()])

    member.edit.assert_not_awaited()
    member.add_roles.assert_not_awaited()


async def test_an_older_sync_cannot_finish_last() -> None:
    member = make_member()
    guild = make_guild(member)
    services = make_services(AsyncMock(side_effect=[make_player(elo=0), make_player(elo=5)]))
    first_edit_started = asyncio.Event()
    let_first_edit_finish = asyncio.Event()
    finished: list[str] = []

    async def edit(*, nick: str) -> None:
        if nick == "Sam [0]":
            first_edit_started.set()
            await let_first_edit_finish.wait()

        finished.append(nick)

    member.edit.side_effect = edit

    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(sync_players(services, guild, [make_player()]))
        await first_edit_started.wait()

        tasks.create_task(sync_players(services, guild, [make_player()]))
        await asyncio.sleep(0.01)
        let_first_edit_finish.set()

    assert finished == ["Sam [0]", "Sam [5]"]


async def test_drop_from_games_covers_queues_and_parties() -> None:
    services: Any = SimpleNamespace(
        queues=SimpleNamespace(drop_player=AsyncMock()),
        parties=SimpleNamespace(drop_player=AsyncMock()),
    )

    await drop_from_games(services, GUILD_ID, USER_ID)

    services.queues.drop_player.assert_awaited_once_with(GUILD_ID, USER_ID)
    services.parties.drop_player.assert_awaited_once_with(GUILD_ID, USER_ID)
