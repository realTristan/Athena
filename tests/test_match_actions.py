"""Finishing and fixing matches, with the commands and the buttons."""

from unittest.mock import MagicMock

import discord
import pytest

from athena.actions.match_channels import create_match_channels
from athena.actions.match_results import cancel_match, report_match, undo_match
from athena.cogs.matches import MAX_LISTED_ROLLBACKS, MatchesCog, TeamConverter, rollback_text
from athena.database.models import Match
from athena.domain.enums import MatchStatus, TeamColour
from athena.errors import AthenaError
from athena.services.container import Services
from athena.ui.match_buttons import MatchAction, MatchButton, match_buttons
from tests.fakes import (
    CATEGORY_ID,
    GUILD_ID,
    LOBBY_ID,
    MOD_ROLE_ID,
    PLAYER_IDS,
    add_category,
    field_value,
    http_error,
    make_bot,
    make_context,
    make_guild,
    make_interaction,
    make_lobby,
    make_member,
    make_role,
    queue_players,
    sent_embed,
)

MOD_ID = 50
SUB_ID = 60
MATCH_NUMBER = 1


@pytest.fixture
def guild() -> MagicMock:
    server = make_guild()

    for user_id in PLAYER_IDS:
        make_member(server, user_id)

    make_member(server, MOD_ID, roles=(make_role(MOD_ROLE_ID),))
    return server


@pytest.fixture
def cog(services: Services) -> MatchesCog:
    return MatchesCog(make_bot(services))


async def start_match(services: Services) -> Match:
    """Match #1, with a stored category."""
    await services.guilds.update(GUILD_ID, mod_role_id=MOD_ROLE_ID)
    await make_lobby(services)
    await queue_players(services, PLAYER_IDS)

    match = await services.matches.get(GUILD_ID, MATCH_NUMBER)
    await services.matches.set_category(match.id, CATEGORY_ID)
    return match


async def stored_match(services: Services) -> Match:
    return await services.matches.get(GUILD_ID, MATCH_NUMBER)


async def test_report_command(services: Services, guild: MagicMock, cog: MatchesCog) -> None:
    match = await start_match(services)
    category = add_category(guild)
    ctx = make_context(services, guild.get_member(MOD_ID))

    await cog.report.callback(cog, ctx, MATCH_NUMBER, TeamColour.BLUE)

    embed = sent_embed(ctx.send)
    assert field_value(embed, "Status") == "Reported"
    assert field_value(embed, "Winner") == "Blue"
    assert "(captain)" in field_value(embed, "Orange team")

    category.delete.assert_awaited_once()
    assert all(channel.delete.await_count == 1 for channel in category.channels)
    assert (await stored_match(services)).category_id is None

    winner_id = match.team(TeamColour.BLUE)[0]
    assert guild.get_member(winner_id).edit.await_args.kwargs["nick"].endswith("[5]")


async def test_report_from_a_deleted_match_channel(
    services: Services, guild: MagicMock, cog: MatchesCog
) -> None:
    await start_match(services)
    ctx = make_context(services, guild.get_member(MOD_ID))
    ctx.send.side_effect = http_error(discord.NotFound, 404)

    await cog.cancel.callback(cog, ctx, MATCH_NUMBER)

    assert (await stored_match(services)).status is MatchStatus.CANCELLED


async def test_already_deleted_channels_are_fine(services: Services, guild: MagicMock) -> None:
    await start_match(services)
    category = add_category(guild)
    category.channels[0].delete.side_effect = http_error(discord.NotFound, 404)

    await cancel_match(services, guild, MATCH_NUMBER)

    category.delete.assert_awaited_once()
    assert (await stored_match(services)).category_id is None


async def test_missing_category_is_forgotten(services: Services, guild: MagicMock) -> None:
    await start_match(services)

    await cancel_match(services, guild, MATCH_NUMBER)

    assert (await stored_match(services)).category_id is None


async def test_refused_delete_keeps_the_category_id(services: Services, guild: MagicMock) -> None:
    await start_match(services)
    add_category(guild).delete.side_effect = http_error()

    await report_match(services, guild, MATCH_NUMBER, TeamColour.ORANGE)

    match = await stored_match(services)
    assert match.status is MatchStatus.REPORTED
    assert match.category_id == CATEGORY_ID


async def test_undo_takes_the_elo_back(services: Services, guild: MagicMock) -> None:
    match = await start_match(services)
    await report_match(services, guild, MATCH_NUMBER, TeamColour.BLUE)

    undone = await undo_match(services, guild, MATCH_NUMBER)

    player = await services.players.get(GUILD_ID, match.team(TeamColour.BLUE)[0])
    assert undone.status is MatchStatus.ONGOING
    assert player.elo == 0


async def test_undo_command_brings_the_buttons_back(
    services: Services, guild: MagicMock, cog: MatchesCog
) -> None:
    await start_match(services)
    await report_match(services, guild, MATCH_NUMBER, TeamColour.BLUE)
    ctx = make_context(services, guild.get_member(MOD_ID))

    await cog.undo.callback(cog, ctx, MATCH_NUMBER)

    buttons = ctx.send.await_args.kwargs["view"].children
    assert [button.number for button in buttons] == [MATCH_NUMBER] * len(MatchAction)


async def test_replace_updates_the_channels(
    services: Services, guild: MagicMock, cog: MatchesCog
) -> None:
    await start_match(services)
    category = add_category(guild)
    sub = make_member(guild, SUB_ID)
    await services.players.register(GUILD_ID, SUB_ID, "Sub")
    leaving = guild.get_member(1)
    ctx = make_context(services, guild.get_member(MOD_ID))

    await cog.replace.callback(cog, ctx, leaving, sub, MATCH_NUMBER)

    for channel in (category, *category.channels):
        overwrites = channel.edit.await_args.kwargs["overwrites"]
        assert sub in overwrites
        assert leaving not in overwrites


async def test_rollback_command(services: Services, guild: MagicMock, cog: MatchesCog) -> None:
    match = await start_match(services)
    await report_match(services, guild, MATCH_NUMBER, TeamColour.BLUE)
    cheater = guild.get_member(match.team(TeamColour.BLUE)[0])
    ctx = make_context(services, guild.get_member(MOD_ID))

    await cog.rollback.callback(cog, ctx, cheater)
    assert "#1" in (sent_embed(ctx.send).description or "")

    await cog.rollback.callback(cog, ctx, cheater)
    assert "doesn't have any wins" in (sent_embed(ctx.send).description or "")


def test_long_rollbacks_are_shortened() -> None:
    user = MagicMock(spec=discord.User, mention="<@1>")
    numbers = range(1, MAX_LISTED_ROLLBACKS + 4)

    assert rollback_text(user, numbers).endswith("#50 and 3 more.")


async def test_showing_matches(services: Services, guild: MagicMock, cog: MatchesCog) -> None:
    ctx = make_context(services, guild.get_member(1), channel_id=LOBBY_ID)

    with pytest.raises(AthenaError, match="any matches"):
        await cog.lastmatch.callback(cog, ctx)

    await start_match(services)

    await cog.lastmatch.callback(cog, ctx)
    assert sent_embed(ctx.send).title == "Match #1"

    await cog.show.callback(cog, ctx, MATCH_NUMBER)
    assert sent_embed(ctx.send).title == "Match #1"

    await cog.recent.callback(cog, ctx, 5)
    assert "**#1**" in (sent_embed(ctx.send).description or "")


async def test_team_converter() -> None:
    assert await TeamConverter().convert(MagicMock(), "Blue") is TeamColour.BLUE

    with pytest.raises(AthenaError, match="blue or orange"):
        await TeamConverter().convert(MagicMock(), "red")


@pytest.mark.parametrize(
    ("action", "status", "winner"),
    [
        (MatchAction.BLUE, MatchStatus.REPORTED, TeamColour.BLUE),
        (MatchAction.ORANGE, MatchStatus.REPORTED, TeamColour.ORANGE),
        (MatchAction.CANCEL, MatchStatus.CANCELLED, None),
    ],
)
async def test_match_buttons(
    services: Services,
    guild: MagicMock,
    action: MatchAction,
    status: MatchStatus,
    winner: TeamColour | None,
) -> None:
    await start_match(services)
    interaction = make_interaction(services, guild.get_member(MOD_ID))

    await MatchButton(action, MATCH_NUMBER).callback(interaction)

    match = await stored_match(services)
    assert (match.status, match.winner) == (status, winner)
    assert field_value(sent_embed(interaction.edit_original_response), "Status") == status.label
    assert interaction.edit_original_response.await_args.kwargs["view"] is None


async def test_match_button_needs_the_mod_role(services: Services, guild: MagicMock) -> None:
    await start_match(services)
    interaction = make_interaction(services, guild.get_member(1))

    await MatchButton(MatchAction.BLUE, MATCH_NUMBER).callback(interaction)

    assert "mod role" in (sent_embed(interaction.followup.send).description or "")
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True
    interaction.edit_original_response.assert_not_awaited()
    assert (await stored_match(services)).status is MatchStatus.ONGOING


async def test_match_button_double_click_only_counts_once(
    services: Services, guild: MagicMock
) -> None:
    match = await start_match(services)
    interaction = make_interaction(services, guild.get_member(MOD_ID))
    button = MatchButton(MatchAction.BLUE, MATCH_NUMBER)

    await button.callback(interaction)
    await button.callback(interaction)

    player = await services.players.get(GUILD_ID, match.team(TeamColour.BLUE)[0])
    assert player.elo == 5
    assert "already reported" in (sent_embed(interaction.followup.send).description or "")


async def test_button_on_an_outdated_message_updates_it(
    services: Services, guild: MagicMock
) -> None:
    await start_match(services)
    await cancel_match(services, guild, MATCH_NUMBER)
    interaction = make_interaction(services, guild.get_member(MOD_ID))

    await MatchButton(MatchAction.BLUE, MATCH_NUMBER).callback(interaction)

    assert "already cancelled" in (sent_embed(interaction.followup.send).description or "")
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True
    assert field_value(sent_embed(interaction.edit_original_response), "Status") == "Cancelled"
    assert interaction.edit_original_response.await_args.kwargs["view"] is None


async def test_match_buttons_survive_a_restart() -> None:
    view = match_buttons(12)

    for button in view.children:
        assert isinstance(button, MatchButton)
        found = MatchButton.__discord_ui_compiled_template__.fullmatch(button.custom_id)
        assert found is not None

        rebuilt = await MatchButton.from_custom_id(MagicMock(), button.item, found)
        assert (rebuilt.action, rebuilt.number) == (button.action, 12)

    assert view.is_persistent()


async def test_channels_made_after_a_match_ends_are_deleted(
    services: Services, guild: MagicMock
) -> None:
    match = await start_match(services)
    category = add_category(guild)
    await services.matches.cancel(GUILD_ID, MATCH_NUMBER)

    await create_match_channels(services, guild, match)

    category.delete.assert_awaited_once()
    assert (await stored_match(services)).category_id is None
