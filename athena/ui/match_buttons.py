"""The buttons mods use to finish a match. They keep working after a restart."""

import re
from enum import StrEnum
from typing import Any, Self

import discord

from athena.access import check_access
from athena.actions.match_results import cancel_match, report_match
from athena.database.models import Match
from athena.domain.enums import Access, MatchStatus, TeamColour
from athena.errors import AthenaError
from athena.services.container import Services
from athena.ui.interaction_errors import member_of, reply_to_error
from athena.ui.match_embeds import match_embed


class MatchAction(StrEnum):
    BLUE = "blue"
    ORANGE = "orange"
    CANCEL = "cancel"


LABELS = {
    MatchAction.BLUE: "Blue won",
    MatchAction.ORANGE: "Orange won",
    MatchAction.CANCEL: "Cancel match",
}

STYLES = {
    MatchAction.BLUE: discord.ButtonStyle.primary,
    MatchAction.ORANGE: discord.ButtonStyle.secondary,
    MatchAction.CANCEL: discord.ButtonStyle.danger,
}


async def finish_match(
    services: Services, guild: discord.Guild, action: MatchAction, number: int
) -> Match:
    if action is MatchAction.CANCEL:
        return await cancel_match(services, guild, number)

    return await report_match(services, guild, number, TeamColour(action.value))


class MatchButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"athena:match:(?P<action>{'|'.join(MatchAction)}):(?P<number>\d+)",
):
    def __init__(self, action: MatchAction, number: int) -> None:
        super().__init__(
            discord.ui.Button(
                label=LABELS[action],
                style=STYLES[action],
                custom_id=f"athena:match:{action}:{number}",
            )
        )
        self.action = action
        self.number = number

    @classmethod
    async def from_custom_id(
        cls,
        _interaction: discord.Interaction[Any],
        _item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> Self:
        return cls(MatchAction(match["action"]), int(match["number"]))

    async def callback(self, interaction: discord.Interaction[Any]) -> None:
        try:
            await self._handle_click(interaction)
        except Exception as error:
            await reply_to_error(interaction, error)

    async def _handle_click(self, interaction: discord.Interaction[Any]) -> None:
        await interaction.response.defer()

        services: Services = interaction.client.services
        member = member_of(interaction)

        await check_access(services, member, Access.MOD)

        try:
            match = await finish_match(services, member.guild, self.action, self.number)
        except AthenaError as error:
            # A command probably finished it already, so this message is out of date.
            match = await services.matches.get(member.guild.id, self.number)
            await reply_to_error(interaction, error)

        view = match_buttons(match.number) if match.status is MatchStatus.ONGOING else None
        await interaction.edit_original_response(embed=match_embed(match), view=view)


def match_buttons(number: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)

    for action in MatchAction:
        view.add_item(MatchButton(action, number))

    return view
