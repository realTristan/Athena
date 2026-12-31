from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import discord
import pytest

from athena.access import check_assignable
from athena.cogs.bans import BansCog
from athena.cogs.elo_roles import EloRolesCog
from athena.cogs.lobbies import LobbiesCog
from athena.cogs.players import PlayersCog
from athena.cogs.settings import SettingsCog
from athena.cogs.stats import StatsCog
from athena.errors import AthenaError
from athena.services.container import Services
from athena.ui.lobby_views import LobbyNumbersModal, LobbyView
from athena.ui.settings_views import SettingsView
from tests.fakes import (
    GUILD_ID,
    LOBBY_ID,
    MOD_ROLE_ID,
    add_channel,
    http_error,
    make_context,
    make_guild,
    make_interaction,
    make_member,
    make_role,
    sent_embed,
)

USER_ID = 1
ADMIN_ID = 2


@pytest.fixture
def guild() -> MagicMock:
    guild = make_guild()
    guild.name = "Test server"
    guild.owner = None
    return guild


@pytest.fixture
def member(guild: MagicMock) -> MagicMock:
    return make_member(guild, USER_ID)


@pytest.fixture
def admin(guild: MagicMock) -> MagicMock:
    return make_member(guild, ADMIN_ID, administrator=True)


async def run(cog: Any, name: str, ctx: MagicMock, /, *args: Any, **kwargs: Any) -> str:
    """Run a command's callback and return the reply's text."""
    await getattr(cog, name).callback(cog, ctx, *args, **kwargs)
    return sent_embed(ctx.send).description or ""


# Players


async def test_register_defaults_to_the_discord_name(services: Services, member: MagicMock) -> None:
    member.display_name = "Player 1 [35]"
    role = make_role(50)
    member.guild.get_role.side_effect = {50: role}.get
    await services.guilds.update(GUILD_ID, register_role_id=50)
    ctx = make_context(services, member)

    await run(PlayersCog(ctx.bot), "register", ctx)

    player = await services.players.get(GUILD_ID, USER_ID)
    assert player.name == "Player 1"
    member.add_roles.assert_awaited_once_with(role)
    member.edit.assert_awaited_once_with(nick="Player 1 [0]")


async def test_register_channel(services: Services, member: MagicMock, admin: MagicMock) -> None:
    await services.guilds.update(GUILD_ID, register_channel_id=777)
    ctx = make_context(services, member)
    admin_ctx = make_context(services, admin)
    allowed_ctx = make_context(services, member, channel_id=777)
    cog = PlayersCog(ctx.bot)

    with pytest.raises(AthenaError, match="<#777>"):
        await run(cog, "register", ctx)

    await run(cog, "register", admin_ctx, name="Boss")
    await run(cog, "register", allowed_ctx, name="Two words")

    assert (await services.players.get(GUILD_ID, USER_ID)).name == "Two words"


async def test_register_without_a_global_name(services: Services, member: MagicMock) -> None:
    member.global_name = None
    ctx = make_context(services, member)

    assert "**player1**" in await run(PlayersCog(ctx.bot), "register", ctx)


async def test_names_cannot_be_mentions(services: Services, member: MagicMock) -> None:
    ctx = make_context(services, member)
    cog = PlayersCog(ctx.bot)

    with pytest.raises(AthenaError, match="=forceregister"):
        await run(cog, "register", ctx, name="<@2> Bob")

    assert await services.players.find(GUILD_ID, USER_ID) is None
    await run(cog, "register", ctx, name="Old")

    with pytest.raises(AthenaError, match="=forcerename"):
        await run(cog, "rename", ctx, name="<@!2> Bob")


async def test_forceregister_refuses_bots(
    services: Services, admin: MagicMock, guild: MagicMock
) -> None:
    ctx = make_context(services, admin)

    with pytest.raises(AthenaError, match="Bots"):
        await run(PlayersCog(ctx.bot), "forceregister", ctx, make_member(guild, 9, bot=True))


async def test_rename_can_be_turned_off(
    services: Services, member: MagicMock, admin: MagicMock
) -> None:
    await services.players.register(GUILD_ID, USER_ID, "Old")
    await services.players.register(GUILD_ID, ADMIN_ID, "Boss")
    ctx = make_context(services, member)
    admin_ctx = make_context(services, admin)
    cog = PlayersCog(ctx.bot)

    await run(cog, "rename", ctx, name="New")
    await services.guilds.update(GUILD_ID, self_rename=False)

    with pytest.raises(AthenaError, match="turned off"):
        await run(cog, "rename", ctx, name="Newer")

    await run(cog, "rename", admin_ctx, name="Big boss")
    assert "Forced" in await run(cog, "forcerename", admin_ctx, member, name="Forced")


async def test_unregister_leaves_the_queue(
    services: Services, admin: MagicMock, member: MagicMock
) -> None:
    await services.lobbies.create(GUILD_ID, LOBBY_ID)
    await services.players.register(GUILD_ID, USER_ID, "One")
    await services.queues.join(GUILD_ID, LOBBY_ID, USER_ID)
    ctx = make_context(services, admin)

    await run(PlayersCog(ctx.bot), "unregister", ctx, MagicMock(spec=discord.User, id=USER_ID))

    assert (await services.queues.show(GUILD_ID, LOBBY_ID)).queue.everyone == []


# Stats


async def test_stats_commands(services: Services, member: MagicMock, admin: MagicMock) -> None:
    await services.lobbies.create(GUILD_ID, LOBBY_ID)
    await services.players.register(GUILD_ID, USER_ID, "One")
    member.display_avatar.url = "https://example.com/avatar.png"
    ctx = make_context(services, member)
    cog = StatsCog(ctx.bot)

    assert "**5** elo" in await run(cog, "win", ctx, [member, member])
    assert "**3** elo" in await run(cog, "lose", ctx, [member])
    assert "**Matches:** 2" in await run(cog, "stats", ctx)
    assert "[**3**]" in await run(cog, "leaderboard", ctx)

    await run(cog, "set_elo", ctx, member, 100)
    await run(cog, "set_wins", ctx, member, 10)
    assert "losses to **4**" in await run(cog, "set_losses", ctx, member, 4)
    member.edit.assert_awaited_with(nick="One [100]")

    await run(cog, "reset", ctx, member)
    assert (await services.players.get(GUILD_ID, USER_ID)).matches_played == 0


async def test_win_needs_players(services: Services, admin: MagicMock, guild: MagicMock) -> None:
    ctx = make_context(services, admin)
    cog = StatsCog(ctx.bot)
    crowd = [make_member(guild, user_id) for user_id in range(10, 31)]

    with pytest.raises(AthenaError, match="at least one"):
        await run(cog, "win", ctx, [])

    with pytest.raises(AthenaError, match="20 players"):
        await run(cog, "win", ctx, crowd)


async def test_reset_all(services: Services, admin: MagicMock, member: MagicMock) -> None:
    await services.players.register(GUILD_ID, USER_ID, "One")
    ctx = make_context(services, admin)

    await run(StatsCog(ctx.bot), "reset_all", ctx)

    ctx.defer.assert_awaited_once()
    member.edit.assert_awaited_once_with(nick="One [0]")


# Bans


async def test_ban_and_unban(services: Services, admin: MagicMock, member: MagicMock) -> None:
    await services.lobbies.create(GUILD_ID, LOBBY_ID)
    await services.players.register(GUILD_ID, USER_ID, "One")
    await services.queues.join(GUILD_ID, LOBBY_ID, USER_ID)
    ctx = make_context(services, admin)
    cog = BansCog(ctx.bot)
    expected_end = discord.utils.utcnow() + timedelta(days=1, hours=12)

    reply = await run(cog, "ban", ctx, member, "1d12h", reason="Being rude")

    shown_end = int(reply.split("<t:")[1].split(">")[0].split(":")[0])
    assert shown_end == pytest.approx(expected_end.timestamp(), abs=5)
    assert "Being rude" in reply
    assert f"**Banned by:** {admin.mention}" in reply
    assert (await services.queues.show(GUILD_ID, LOBBY_ID)).queue.everyone == []

    await run(cog, "unban", ctx, member)
    await services.queues.join(GUILD_ID, LOBBY_ID, USER_ID)

    with pytest.raises(AthenaError, match="unban yourself"):
        await run(cog, "unban", ctx, admin)


# Roles


async def test_role_settings(services: Services, admin: MagicMock, guild: MagicMock) -> None:
    ctx = make_context(services, admin)
    cog = SettingsCog(ctx.bot)
    role = make_role(MOD_ROLE_ID)
    role.is_default.return_value = False

    for name in ("modrole", "adminrole"):
        await run(cog, f"set_{name}", ctx, role)
        assert role.mention in await run(cog, f"show_{name}", ctx)

        await run(cog, f"delete_{name}", ctx)
        assert "Not set" in await run(cog, f"show_{name}", ctx)

        with pytest.raises(AthenaError, match="@everyone"):
            await run(cog, f"set_{name}", ctx, guild.default_role)


async def test_regrole_and_elorole_need_a_safe_role(
    services: Services, admin: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = make_context(services, admin)
    settings_cog = SettingsCog(ctx.bot)
    elo_cog = EloRolesCog(ctx.bot)
    unsafe = make_role(60)
    unsafe.is_default.return_value = True

    with pytest.raises(AthenaError):
        check_assignable(unsafe, admin)

    with pytest.raises(AthenaError):
        await run(settings_cog, "set_regrole", ctx, unsafe)

    with pytest.raises(AthenaError):
        await run(elo_cog, "add", ctx, unsafe, 10)

    monkeypatch.setattr("athena.cogs.settings.check_assignable", lambda *_: None)
    monkeypatch.setattr("athena.cogs.elo_roles.check_assignable", lambda *_: None)
    role = make_role(61)

    await run(settings_cog, "set_regrole", ctx, role)
    assert role.mention in await run(settings_cog, "show_regrole", ctx)
    await run(settings_cog, "delete_regrole", ctx)

    await run(elo_cog, "add", ctx, role, 1_500)
    assert "1,500" in await run(elo_cog, "show", ctx)
    await run(elo_cog, "delete", ctx, role)
    assert "aren't any" in await run(elo_cog, "show", ctx)


# Settings menu


async def test_settings_menu(services: Services, admin: MagicMock, guild: MagicMock) -> None:
    ctx = make_context(services, admin)
    await SettingsCog(ctx.bot).settings.callback(SettingsCog(ctx.bot), ctx)
    view = ctx.send.await_args.kwargs["view"]
    channel = add_channel(guild, 300)
    interaction = make_interaction(services, admin)

    assert isinstance(view, SettingsView)
    assert await view.interaction_check(interaction)

    view.register_channel._values = [channel]
    await view.register_channel.callback(interaction)
    view.match_log_channel._values = [channel]
    await view.match_log_channel.callback(interaction)
    await view.self_rename.callback(interaction)
    await view.match_channels.callback(interaction)

    settings = await services.guilds.settings(GUILD_ID)
    assert settings.register_channel_id == settings.match_log_channel_id == 300
    assert (settings.self_rename, settings.match_channels) == (False, True)
    assert view.self_rename.label == "Self-renaming: Off"
    assert [value.id for value in view.register_channel.default_values] == [300]

    view.register_channel._values = []
    await view.register_channel.callback(interaction)

    assert (await services.guilds.settings(GUILD_ID)).register_channel_id is None
    assert view.register_channel.default_values == []


async def test_menus_check_the_user_on_every_click(
    services: Services, admin: MagicMock, member: MagicMock, guild: MagicMock
) -> None:
    settings = await services.guilds.settings(GUILD_ID)
    view = SettingsView(services, ADMIN_ID, guild, settings)

    with pytest.raises(AthenaError, match="opened this menu"):
        await view.interaction_check(make_interaction(services, member))

    admin.guild_permissions = discord.Permissions.none()
    interaction = make_interaction(services, admin)

    with pytest.raises(AthenaError, match="admin role") as denied:
        await view.interaction_check(interaction)

    await view.on_error(interaction, denied.value, view.self_rename)
    interaction.response.send_message.assert_awaited_once()


async def test_menus_turn_off_after_a_while(services: Services, guild: MagicMock) -> None:
    view = SettingsView(services, ADMIN_ID, guild, await services.guilds.settings(GUILD_ID))
    await view.on_timeout()

    view.message = MagicMock(spec=discord.Message)
    view.message.edit.side_effect = http_error()
    await view.on_timeout()

    view.message.edit.assert_awaited_once_with(view=view)
    assert all(item.disabled for item in view.children)  # type: ignore[attr-defined]


# Lobbies


async def test_lobby_commands(services: Services, admin: MagicMock) -> None:
    await services.lobbies.create(GUILD_ID, 12345)
    ctx = make_context(services, admin)
    cog = LobbiesCog(ctx.bot)

    assert "aren't any" in await run(cog, "show", ctx)
    assert "(2/10)" in await run(cog, "add", ctx)
    assert await run(cog, "show", ctx) == f"<#{LOBBY_ID}>"
    assert "**Queue size:** 10" in await run(cog, "info", ctx)
    assert "**Maps:** None" in await run(cog, "info", ctx)

    assert "any maps" in await run(cog, "maps", ctx)
    await run(cog, "addmap", ctx, name="Dust 2")
    assert await run(cog, "maps", ctx) == "Dust 2"
    await run(cog, "addmap", ctx, name="de_mirage")
    assert "**Maps:** Dust 2, de\\_mirage" in await run(cog, "info", ctx)
    await run(cog, "delmap", ctx, name="dust 2")

    await run(cog, "panel", ctx)
    assert ctx.send.await_args.kwargs["view"] is not None

    await run(cog, "delete", ctx)

    with pytest.raises(AthenaError, match="isn't a lobby"):
        await run(cog, "info", ctx)


async def test_threads_cannot_be_lobbies(
    services: Services, admin: MagicMock, guild: MagicMock
) -> None:
    thread = add_channel(guild, 700, discord.Thread)
    ctx = make_context(services, admin, channel_id=thread.id)

    with pytest.raises(AthenaError, match="not a thread"):
        await run(LobbiesCog(ctx.bot), "add", ctx)

    assert await services.lobbies.all(GUILD_ID) == []


@pytest.fixture
async def lobby_view(services: Services, admin: MagicMock) -> LobbyView:
    await services.lobbies.create(GUILD_ID, LOBBY_ID)
    ctx = make_context(services, admin)
    cog = LobbiesCog(ctx.bot)
    await run(cog, "settings", ctx)

    view: LobbyView = ctx.send.await_args.kwargs["view"]
    return view


async def test_lobby_switches(services: Services, admin: MagicMock, lobby_view: LobbyView) -> None:
    interaction = make_interaction(services, admin)

    await lobby_view.negative_elo.callback(interaction)
    await lobby_view.pick_teams.callback(interaction)
    await lobby_view.pick_map.callback(interaction)

    lobby = await services.lobbies.get(GUILD_ID, LOBBY_ID)
    assert (lobby.negative_elo, lobby.pick_teams, lobby.pick_map) == (False, False, True)
    assert lobby_view.pick_map.label == "Map picking: On"


async def open_modal(
    services: Services, admin: MagicMock, view: LobbyView
) -> tuple[LobbyNumbersModal, MagicMock]:
    interaction = make_interaction(services, admin)
    await view.change_numbers.callback(interaction)

    modal: LobbyNumbersModal = interaction.response.send_modal.await_args.args[0]
    return modal, make_interaction(services, admin)


async def test_lobby_numbers(services: Services, admin: MagicMock, lobby_view: LobbyView) -> None:
    modal, interaction = await open_modal(services, admin, lobby_view)
    inputs = (modal.queue_size, modal.party_size, modal.win_elo, modal.loss_elo)

    assert [text_input.default for text_input in inputs] == ["10", "1", "5", "2"]
    assert len(modal.to_dict()["components"]) == 4

    for text_input, value in zip(inputs, ("8", "2", "30", "20"), strict=True):
        text_input._value = value

    assert await modal.interaction_check(interaction)
    await modal.on_submit(interaction)

    lobby = await services.lobbies.get(GUILD_ID, LOBBY_ID)
    assert (lobby.queue_size, lobby.party_size, lobby.win_elo, lobby.loss_elo) == (8, 2, 30, 20)


@pytest.mark.parametrize(
    ("queue_size", "message"),
    [("ten", "whole number"), ("", "whole number"), ("7", "even"), ("22", "from 4 to 20")],
)
async def test_bad_lobby_numbers(
    services: Services, admin: MagicMock, lobby_view: LobbyView, queue_size: str, message: str
) -> None:
    modal, interaction = await open_modal(services, admin, lobby_view)

    for text_input in (modal.party_size, modal.win_elo, modal.loss_elo):
        text_input._value = "1"

    modal.queue_size._value = queue_size

    with pytest.raises(AthenaError, match=message) as refused:
        await modal.on_submit(interaction)

    await modal.on_error(interaction, refused.value)
    assert message in (sent_embed(interaction.response.send_message).description or "")
