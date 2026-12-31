"""The queue panel, and the list of buttons that keep working after a restart."""

import re
from enum import StrEnum
from typing import Any, Self

import discord

from athena.constants import DEFAULT_PREFIX
from athena.match_announcements import announce_match
from athena.services.container import Services
from athena.services.queues import QueueUpdate
from athena.ui.interaction_errors import member_of, reply_to_error
from athena.ui.match_buttons import MatchButton
from athena.ui.queue_embeds import queue_embed


class QueueAction(StrEnum):
    JOIN = "join"
    LEAVE = "leave"

    @property
    def label(self) -> str:
        return self.value.capitalize()


STYLES = {
    QueueAction.JOIN: discord.ButtonStyle.success,
    QueueAction.LEAVE: discord.ButtonStyle.danger,
}


async def change_queue(
    services: Services, member: discord.Member, action: QueueAction, lobby_id: int
) -> QueueUpdate:
    if action is QueueAction.JOIN:
        return await services.queues.join(member.guild.id, lobby_id, member.id)

    return await services.queues.leave(member.guild.id, lobby_id, member.id)


class QueueButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"athena:queue:(?P<action>join|leave):(?P<lobby_id>\d+)",
):
    def __init__(self, action: QueueAction, lobby_id: int) -> None:
        super().__init__(
            discord.ui.Button(
                label=action.label,
                style=STYLES[action],
                custom_id=f"athena:queue:{action}:{lobby_id}",
            )
        )
        self.action = action
        self.lobby_id = lobby_id

    @classmethod
    async def from_custom_id(
        cls,
        _interaction: discord.Interaction[Any],
        _item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> Self:
        return cls(QueueAction(match["action"]), int(match["lobby_id"]))

    async def callback(self, interaction: discord.Interaction[Any]) -> None:
        try:
            await self._handle_click(interaction)
        except Exception as error:
            await reply_to_error(interaction, error)

    async def _handle_click(self, interaction: discord.Interaction[Any]) -> None:
        await interaction.response.defer()

        bot = interaction.client
        services: Services = bot.services
        member = member_of(interaction)
        update = await change_queue(services, member, self.action, self.lobby_id)

        if update.match is not None:
            lobby = bot.get_partial_messageable(self.lobby_id, guild_id=member.guild.id)
            await announce_match(services, member.guild, update.match, lobby)

        # Others may have clicked in the meantime, so show the queue as it is now.
        latest = await services.queues.show(member.guild.id, self.lobby_id)
        embed, view = queue_panel(latest, bot.prefix)

        await interaction.edit_original_response(embed=embed, view=view)


def queue_panel(
    update: QueueUpdate, prefix: str = DEFAULT_PREFIX
) -> tuple[discord.Embed, discord.ui.View]:
    """The message people can queue from by clicking."""
    view = discord.ui.View(timeout=None)

    for action in QueueAction:
        view.add_item(QueueButton(action, update.lobby.channel_id))

    return queue_embed(update, prefix), view


PERSISTENT_BUTTONS = (QueueButton, MatchButton)
