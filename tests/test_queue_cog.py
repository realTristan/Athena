"""The queue commands, the panel buttons and what happens when a match starts."""

from unittest.mock import MagicMock

import discord
import pytest

from athena.bot import PERSISTENT_BUTTONS
from athena.cogs.queue import QueueCog
from athena.domain.enums import MatchStatus
from athena.errors import AthenaError
from athena.services.container import Services
from athena.ui.interaction_errors import UNEXPECTED_ERROR
from athena.ui.queue_panel import QueueAction, QueueButton, queue_panel
from tests.fakes import (
    CATEGORY_ID,
    GUILD_ID,
    LOBBY_ID,
    LOG_CHANNEL_ID,
    PLAYER_IDS,
    add_category,
    add_channel,
    field_value,
    http_error,
    make_bot,
    make_context,
    make_guild,
    make_interaction,
    make_lobby,
    make_member,
    queue_players,
    sent_embed,
)

ALMOST_FULL = PLAYER_IDS[:-1]
LAST_PLAYER = PLAYER_IDS[-1]


@pytest.fixture
def guild() -> MagicMock:
    server = make_guild()

    for user_id in PLAYER_IDS:
        make_member(server, user_id)

    return server


@pytest.fixture
def cog(services: Services) -> QueueCog:
    return QueueCog(make_bot(services))


async def enable_announcements(services: Services) -> None:
    await services.guilds.update(GUILD_ID, match_channels=True, match_log_channel_id=LOG_CHANNEL_ID)


async def test_join_shows_the_queue(services: Services, guild: MagicMock, cog: QueueCog) -> None:
    await make_lobby(services)
    ctx = make_context(services, guild.get_member(1))

    await cog.join.callback(cog, ctx)

    embed = sent_embed(ctx.send)
    assert embed.title == "Queue [1/4]"
    assert embed.description == "<@1>"


async def test_leave_and_clear(services: Services, guild: MagicMock, cog: QueueCog) -> None:
    await make_lobby(services)
    await queue_players(services, (1, 2, 3))
    ctx = make_context(services, guild.get_member(1))

    await cog.leave.callback(cog, ctx)
    assert sent_embed(ctx.send).title == "Queue [2/4]"

    await cog.forceleave.callback(cog, ctx, MagicMock(spec=discord.User, id=2))
    assert sent_embed(ctx.send).title == "Queue [1/4]"

    await cog.clear.callback(cog, ctx)
    assert sent_embed(ctx.send).title == "Queue [0/4]"


async def test_forcejoin_announces_the_match_everywhere(
    services: Services, guild: MagicMock, cog: QueueCog
) -> None:
    await make_lobby(services)
    await enable_announcements(services)
    await queue_players(services, ALMOST_FULL)
    log = add_channel(guild, LOG_CHANNEL_ID)
    add_category(guild)
    ctx = make_context(services, guild.get_member(1))

    await cog.forcejoin.callback(cog, ctx, guild.get_member(LAST_PLAYER))

    assert sent_embed(ctx.send).title == "Match #1"
    assert sent_embed(log.send).title == "Match #1"
    assert len(log.send.await_args.kwargs["view"].children) == 3

    overwrites = guild.create_category.await_args.kwargs["overwrites"]
    assert overwrites[guild.default_role].connect is False
    assert overwrites[guild.default_role].send_messages is False
    assert all(overwrites[guild.get_member(user_id)].connect for user_id in PLAYER_IDS)
    assert overwrites[guild.me].send_messages is True

    guild.create_text_channel.assert_awaited_once()
    assert guild.create_voice_channel.await_count == 2
    assert (await services.matches.get(GUILD_ID, 1)).category_id == CATEGORY_ID


async def test_picking_ends_in_a_match(services: Services, guild: MagicMock, cog: QueueCog) -> None:
    await make_lobby(services, pick_teams=True)
    await services.lobbies.add_map(GUILD_ID, LOBBY_ID, "Dust_2")
    await services.lobbies.update_switches(GUILD_ID, LOBBY_ID, pick_map=True)
    await queue_players(services, PLAYER_IDS)

    queue = (await services.queues.show(GUILD_ID, LOBBY_ID)).queue
    blue_captain = make_context(services, guild.get_member(queue.blue[0]))

    await cog.queue.callback(cog, blue_captain)
    picking = sent_embed(blue_captain.send)
    assert f"<@{queue.blue[0]}>" in (picking.description or "")
    assert "=pick @user" in (picking.description or "")
    assert field_value(picking, "Blue team") == f"<@{queue.blue[0]}> (captain)"
    assert str(queue.waiting[0]) in field_value(picking, "Available players")

    await cog.pick.callback(cog, blue_captain, guild.get_member(queue.waiting[0]))
    map_phase = sent_embed(blue_captain.send)
    assert map_phase.title == "Picking a map"
    assert "blue captain" in (map_phase.description or "")
    assert "Dust\\_2" in (map_phase.description or "")

    await cog.pickmap.callback(cog, blue_captain, name="dust_2")
    assert sent_embed(blue_captain.send).title == "Match #1"


async def test_match_survives_discord_refusing_everything(
    services: Services, guild: MagicMock, cog: QueueCog
) -> None:
    await make_lobby(services)
    await enable_announcements(services)
    await queue_players(services, ALMOST_FULL)
    log = add_channel(guild, LOG_CHANNEL_ID)
    log.send.side_effect = http_error()
    guild.create_category.side_effect = http_error()
    ctx = make_context(services, guild.get_member(LAST_PLAYER))
    ctx.send.side_effect = http_error()

    await cog.join.callback(cog, ctx)

    log.send.assert_awaited_once()
    match = await services.matches.get(GUILD_ID, 1)
    assert match.status is MatchStatus.ONGOING
    assert match.category_id is None


async def test_category_is_remembered_when_a_channel_fails(
    services: Services, guild: MagicMock, cog: QueueCog
) -> None:
    await make_lobby(services)
    await enable_announcements(services)
    await queue_players(services, ALMOST_FULL)
    add_category(guild)
    guild.create_text_channel.side_effect = http_error()

    await cog.join.callback(cog, make_context(services, guild.get_member(LAST_PLAYER)))

    assert (await services.matches.get(GUILD_ID, 1)).category_id == CATEGORY_ID


async def test_panel_button_edits_the_panel(services: Services, guild: MagicMock) -> None:
    await make_lobby(services)
    interaction = make_interaction(services, guild.get_member(1))

    await QueueButton(QueueAction.JOIN, LOBBY_ID).callback(interaction)

    interaction.response.defer.assert_awaited_once()
    assert sent_embed(interaction.edit_original_response).title == "Queue [1/4]"

    await QueueButton(QueueAction.LEAVE, LOBBY_ID).callback(interaction)
    assert sent_embed(interaction.edit_original_response).title == "Queue [0/4]"


async def test_panel_double_click_is_an_ephemeral_error(
    services: Services, guild: MagicMock
) -> None:
    await make_lobby(services)
    interaction = make_interaction(services, guild.get_member(1))
    button = QueueButton(QueueAction.JOIN, LOBBY_ID)

    await button.callback(interaction)
    await button.callback(interaction)

    interaction.edit_original_response.assert_awaited_once()
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True
    assert "already queued" in (sent_embed(interaction.followup.send).description or "")


async def test_panel_button_that_fills_the_queue(services: Services, guild: MagicMock) -> None:
    await make_lobby(services)
    await enable_announcements(services)
    await queue_players(services, ALMOST_FULL)
    log = add_channel(guild, LOG_CHANNEL_ID)
    add_category(guild)
    interaction = make_interaction(services, guild.get_member(LAST_PLAYER))
    lobby = MagicMock(spec=discord.PartialMessageable)
    interaction.client.get_partial_messageable.return_value = lobby

    await QueueButton(QueueAction.JOIN, LOBBY_ID).callback(interaction)

    assert sent_embed(lobby.send).title == "Match #1"
    log.send.assert_awaited_once()
    guild.create_category.assert_awaited_once()
    assert sent_embed(interaction.edit_original_response).title == "Queue [0/4]"


async def test_unexpected_button_error_stays_generic(services: Services, guild: MagicMock) -> None:
    interaction = make_interaction(services, guild.get_member(1))
    interaction.client.services = None

    await QueueButton(QueueAction.JOIN, LOBBY_ID).callback(interaction)

    assert sent_embed(interaction.followup.send).description == UNEXPECTED_ERROR


async def test_panel_buttons_survive_a_restart(services: Services) -> None:
    """Discord only sends back the custom id, so it has to be enough to rebuild the button."""
    await make_lobby(services)
    _, view = queue_panel(await services.queues.show(GUILD_ID, LOBBY_ID), "=")

    for button in view.children:
        assert isinstance(button, QueueButton)
        found = QueueButton.__discord_ui_compiled_template__.fullmatch(button.custom_id)
        assert found is not None

        rebuilt = await QueueButton.from_custom_id(MagicMock(), button.item, found)
        assert (rebuilt.action, rebuilt.lobby_id) == (button.action, LOBBY_ID)

    assert view.is_persistent()
    assert QueueButton in PERSISTENT_BUTTONS


async def test_commands_outside_a_lobby(
    services: Services, guild: MagicMock, cog: QueueCog
) -> None:
    with pytest.raises(AthenaError, match="isn't a lobby"):
        await cog.queue.callback(cog, make_context(services, guild.get_member(1)))
