"""A party invite that only the invited player can answer."""

import logging
from typing import Any

import discord

from athena.discord_errors import DISCORD_ERRORS
from athena.errors import AthenaError
from athena.services.container import Services
from athena.ui.embeds import error_embed, info_embed, success_embed
from athena.ui.owned_view import TimedView

logger = logging.getLogger(__name__)

INVITE_SECONDS = 60
NOT_YOUR_INVITE = "That invite isn't for you."


class PartyInvite(TimedView):
    def __init__(
        self,
        services: Services,
        *,
        lobby_id: int,
        leader: discord.Member,
        invitee: discord.Member,
    ) -> None:
        super().__init__(timeout=INVITE_SECONDS)
        self.services = services
        self.lobby_id = lobby_id
        self.leader = leader
        self.invitee = invitee

    async def send(self, channel: discord.abc.Messageable) -> None:
        """Send the invite, and ping only the invited player."""
        embed = info_embed(
            f"{self.leader.mention} wants you in their party. "
            f"You've got {INVITE_SECONDS} seconds to answer."
        )

        self.message = await channel.send(
            self.invitee.mention,
            embed=embed,
            view=self,
            allowed_mentions=discord.AllowedMentions(users=[self.invitee]),
        )

    async def interaction_check(self, interaction: discord.Interaction[Any], /) -> bool:
        if interaction.user.id != self.invitee.id:
            raise AthenaError(NOT_YOUR_INVITE)

        return True

    async def on_timeout(self) -> None:
        self.accept.disabled = True
        self.decline.disabled = True

        if self.message is None:
            return

        embed = error_embed(f"{self.leader.mention}'s invite to {self.invitee.mention} expired.")

        try:
            await self.message.edit(embed=embed, view=self)
        except DISCORD_ERRORS as error:
            logger.info("Couldn't mark a party invite as expired: %s", error)

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(
        self, interaction: discord.Interaction[Any], _button: discord.ui.Button[Any]
    ) -> None:
        await interaction.response.defer()

        party, max_size = await self.services.parties.accept_invite(
            self.leader.guild.id,
            self.lobby_id,
            leader_id=self.leader.id,
            user_id=self.invitee.id,
        )
        self.stop()

        embed = success_embed(
            f"{self.invitee.mention} joined {self.leader.mention}'s party "
            f"({party.size}/{max_size})."
        )
        await interaction.edit_original_response(embed=embed, view=None)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(
        self, interaction: discord.Interaction[Any], _button: discord.ui.Button[Any]
    ) -> None:
        self.stop()

        embed = error_embed(f"{self.invitee.mention} turned down {self.leader.mention}'s invite.")
        await interaction.response.edit_message(embed=embed, view=None)
