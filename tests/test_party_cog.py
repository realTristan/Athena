"""The party commands and answering an invite."""

from unittest.mock import MagicMock

import discord
import pytest

from athena.cogs.parties import PartiesCog
from athena.errors import AthenaError
from athena.services.container import Services
from athena.ui.party_invite import INVITE_SECONDS, PartyInvite
from tests.fakes import (
    GUILD_ID,
    LOBBY_ID,
    http_error,
    make_bot,
    make_context,
    make_guild,
    make_interaction,
    make_lobby,
    make_member,
    sent_embed,
)

LEADER_ID = 1
INVITEE_ID = 2
STRANGER_ID = 3


@pytest.fixture
def guild() -> MagicMock:
    server = make_guild()

    for user_id in (LEADER_ID, INVITEE_ID, STRANGER_ID):
        make_member(server, user_id)

    return server


@pytest.fixture
def cog(services: Services) -> PartiesCog:
    return PartiesCog(make_bot(services))


@pytest.fixture
async def invite(services: Services, guild: MagicMock) -> PartyInvite:
    """An invite that was sent, from a leader with an empty party."""
    await make_lobby(services)
    await services.parties.create(GUILD_ID, LEADER_ID)

    party_invite = PartyInvite(
        services,
        lobby_id=LOBBY_ID,
        leader=guild.get_member(LEADER_ID),
        invitee=guild.get_member(INVITEE_ID),
    )
    party_invite.message = MagicMock(spec=discord.Message)
    return party_invite


async def click(invite: PartyInvite, button: discord.ui.Button, interaction: MagicMock) -> None:
    """Do what discord.py does with a click."""
    try:
        if await invite.interaction_check(interaction):
            await button.callback(interaction)
    except AthenaError as error:
        await invite.on_error(interaction, error, button)


async def test_party_commands(services: Services, guild: MagicMock, cog: PartiesCog) -> None:
    ctx = make_context(services, guild.get_member(LEADER_ID))

    await cog.create.callback(cog, ctx)
    await cog.show.callback(cog, ctx)
    assert sent_embed(ctx.send).title == "Party [1]"

    await cog.leave.callback(cog, ctx)
    assert "disbanded" in (sent_embed(ctx.send).description or "")

    with pytest.raises(AthenaError, match="<@2> isn't in a party"):
        await cog.show.callback(cog, ctx, guild.get_member(INVITEE_ID))


async def test_invite_pings_only_the_invited_player(
    services: Services, guild: MagicMock, cog: PartiesCog
) -> None:
    await make_lobby(services)
    await services.parties.create(GUILD_ID, LEADER_ID)
    ctx = make_context(services, guild.get_member(LEADER_ID))
    invitee = guild.get_member(INVITEE_ID)

    await cog.invite.callback(cog, ctx, invitee)

    call = ctx.send.await_args
    assert call.args == (invitee.mention,)
    assert call.kwargs["allowed_mentions"].users == [invitee]
    assert call.kwargs["view"].timeout == INVITE_SECONDS
    assert call.kwargs["view"].message is ctx.send.return_value


async def test_bots_cannot_be_invited(
    services: Services, guild: MagicMock, cog: PartiesCog
) -> None:
    ctx = make_context(services, guild.get_member(LEADER_ID))

    with pytest.raises(AthenaError, match="bot"):
        await cog.invite.callback(cog, ctx, make_member(guild, 70, bot=True))


async def test_accept_then_kick(
    services: Services, guild: MagicMock, cog: PartiesCog, invite: PartyInvite
) -> None:
    interaction = make_interaction(services, guild.get_member(INVITEE_ID))

    await click(invite, invite.accept, interaction)

    assert services.parties.show(GUILD_ID, INVITEE_ID).leader == LEADER_ID
    assert "(2/2)" in (sent_embed(interaction.edit_original_response).description or "")
    assert invite.is_finished()

    ctx = make_context(services, guild.get_member(LEADER_ID))
    await cog.kick.callback(cog, ctx, guild.get_member(INVITEE_ID))
    assert services.parties.show(GUILD_ID, LEADER_ID).size == 1


async def test_decline(services: Services, guild: MagicMock, invite: PartyInvite) -> None:
    interaction = make_interaction(services, guild.get_member(INVITEE_ID))

    await click(invite, invite.decline, interaction)

    assert services.parties.show(GUILD_ID, LEADER_ID).size == 1
    assert interaction.response.edit_message.await_args.kwargs["view"] is None
    assert invite.is_finished()


async def test_wrong_user(services: Services, guild: MagicMock, invite: PartyInvite) -> None:
    interaction = make_interaction(services, guild.get_member(STRANGER_ID))

    await click(invite, invite.accept, interaction)

    call = interaction.response.send_message.await_args
    assert call.kwargs["ephemeral"] is True
    assert "isn't for you" in call.kwargs["embed"].description
    assert services.parties.show(GUILD_ID, LEADER_ID).size == 1
    assert not invite.is_finished()


async def test_accept_after_the_party_is_gone(
    services: Services, guild: MagicMock, invite: PartyInvite
) -> None:
    await services.parties.leave(GUILD_ID, LEADER_ID)
    interaction = make_interaction(services, guild.get_member(INVITEE_ID))

    await click(invite, invite.accept, interaction)

    assert "doesn't exist" in (sent_embed(interaction.followup.send).description or "")


async def test_accept_while_already_in_a_party(
    services: Services, guild: MagicMock, invite: PartyInvite
) -> None:
    await services.parties.create(GUILD_ID, INVITEE_ID)
    interaction = make_interaction(services, guild.get_member(INVITEE_ID))

    await click(invite, invite.accept, interaction)

    assert "already in a party" in (sent_embed(interaction.followup.send).description or "")


@pytest.mark.parametrize("error", [None, http_error()])
async def test_timeout(invite: PartyInvite, error: discord.HTTPException | None) -> None:
    assert invite.message is not None
    invite.message.edit.side_effect = error

    await invite.on_timeout()

    assert invite.accept.disabled
    assert invite.decline.disabled
    assert "expired" in (sent_embed(invite.message.edit).description or "")
