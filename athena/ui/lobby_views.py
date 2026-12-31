"""The lobby settings menu, and the form for its numbers."""

from typing import Any, Unpack

import discord
from discord import ui
from discord.utils import escape_markdown

from athena.database.models import Lobby
from athena.domain.names import channel_mention
from athena.errors import AthenaError
from athena.services.container import Services
from athena.services.lobbies import LobbyNumbers, LobbySwitches
from athena.ui.embeds import info_embed
from athena.ui.interaction_errors import reply_to_error
from athena.ui.owned_view import OwnedView, check_menu_access
from athena.ui.toggles import on_or_off, update_toggle

MAX_NUMBER_LENGTH = 6
NO_MAPS = "None"


def map_list(lobby: Lobby) -> str:
    return escape_markdown(", ".join(lobby.map_names)) or NO_MAPS


def lobby_embed(lobby: Lobby) -> discord.Embed:
    lines = (
        f"**Channel:** {channel_mention(lobby.channel_id)}",
        f"**Queue size:** {lobby.queue_size}",
        f"**Party size:** {lobby.party_size}",
        f"**Win elo:** {lobby.win_elo}",
        f"**Loss elo:** {lobby.loss_elo}",
        f"**Negative elo:** {on_or_off(lobby.negative_elo)}",
        f"**Team picking:** {on_or_off(lobby.pick_teams)}",
        f"**Map picking:** {on_or_off(lobby.pick_map)}",
        f"**Maps:** {map_list(lobby)}",
    )

    return info_embed("\n".join(lines), title="Lobby settings")


def parse_number(text: str, name: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise AthenaError(f"{name} has to be a whole number.") from None


def number_input(value: int) -> ui.TextInput[Any]:
    return ui.TextInput(default=str(value), max_length=MAX_NUMBER_LENGTH)


class LobbyView(OwnedView):
    def __init__(self, services: Services, owner_id: int, lobby: Lobby) -> None:
        super().__init__(services, owner_id)
        self.lobby = lobby
        self._update_items()

    @ui.button()
    async def negative_elo(
        self, interaction: discord.Interaction, _: ui.Button["LobbyView"]
    ) -> None:
        await self._save_switch(interaction, negative_elo=not self.lobby.negative_elo)

    @ui.button()
    async def pick_teams(self, interaction: discord.Interaction, _: ui.Button["LobbyView"]) -> None:
        await self._save_switch(interaction, pick_teams=not self.lobby.pick_teams)

    @ui.button()
    async def pick_map(self, interaction: discord.Interaction, _: ui.Button["LobbyView"]) -> None:
        await self._save_switch(interaction, pick_map=not self.lobby.pick_map)

    @ui.button(label="Change sizes and elo", style=discord.ButtonStyle.blurple, row=1)
    async def change_numbers(
        self, interaction: discord.Interaction, _: ui.Button["LobbyView"]
    ) -> None:
        await interaction.response.send_modal(LobbyNumbersModal(self))

    async def show(self, interaction: discord.Interaction, lobby: Lobby) -> None:
        """Update the menu after a setting was saved."""
        self.lobby = lobby
        self._update_items()

        await interaction.response.edit_message(embed=lobby_embed(lobby), view=self)

    async def _save_switch(
        self, interaction: discord.Interaction, **changes: Unpack[LobbySwitches]
    ) -> None:
        lobby = await self.services.lobbies.update_switches(
            self.lobby.guild_id, self.lobby.channel_id, **changes
        )
        await self.show(interaction, lobby)

    def _update_items(self) -> None:
        update_toggle(self.negative_elo, "Negative elo", self.lobby.negative_elo)
        update_toggle(self.pick_teams, "Team picking", self.lobby.pick_teams)
        update_toggle(self.pick_map, "Map picking", self.lobby.pick_map)


class LobbyNumbersModal(ui.Modal, title="Sizes and elo"):
    def __init__(self, view: LobbyView) -> None:
        super().__init__()
        self.view = view

        lobby = view.lobby
        self.queue_size = number_input(lobby.queue_size)
        self.party_size = number_input(lobby.party_size)
        self.win_elo = number_input(lobby.win_elo)
        self.loss_elo = number_input(lobby.loss_elo)

        self.add_item(ui.Label(text="Queue size", component=self.queue_size))
        self.add_item(ui.Label(text="Party size", component=self.party_size))
        self.add_item(ui.Label(text="Win elo", component=self.win_elo))
        self.add_item(ui.Label(text="Loss elo", component=self.loss_elo))

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        await check_menu_access(self.view.services, interaction, self.view.owner_id)
        return True

    async def on_submit(self, interaction: discord.Interaction, /) -> None:
        lobby = self.view.lobby
        updated_lobby = await self.view.services.lobbies.update_numbers(
            lobby.guild_id, lobby.channel_id, self._numbers()
        )
        await self.view.show(interaction, updated_lobby)

    async def on_error(  # type: ignore[override]  # discord.py's own Modal does the same
        self, interaction: discord.Interaction, error: Exception, /
    ) -> None:
        await reply_to_error(interaction, error)

    def _numbers(self) -> LobbyNumbers:
        return LobbyNumbers(
            queue_size=parse_number(self.queue_size.value, "Queue size"),
            party_size=parse_number(self.party_size.value, "Party size"),
            win_elo=parse_number(self.win_elo.value, "Win elo"),
            loss_elo=parse_number(self.loss_elo.value, "Loss elo"),
        )
