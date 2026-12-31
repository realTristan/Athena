"""The server settings menu."""

from typing import Any, Unpack

import discord
from discord import ui

from athena.database.models import GuildSettings
from athena.services.container import Services
from athena.services.guilds import SettingsChanges
from athena.ui.embeds import info_embed
from athena.ui.owned_view import OwnedView

TITLE = "Server settings"
NOT_SET = "Not set"
ON = "On"
OFF = "Off"


def on_or_off(value: bool) -> str:
    return ON if value else OFF


def toggle_style(value: bool) -> discord.ButtonStyle:
    return discord.ButtonStyle.green if value else discord.ButtonStyle.grey


def update_toggle(button: ui.Button[Any], name: str, value: bool) -> None:
    """Make a button show whether its setting is on."""
    button.label = f"{name}: {on_or_off(value)}"
    button.style = toggle_style(value)


def role_text(role_id: int | None) -> str:
    return NOT_SET if role_id is None else f"<@&{role_id}>"


def channel_text(channel_id: int | None) -> str:
    return NOT_SET if channel_id is None else f"<#{channel_id}>"


def settings_embed(settings: GuildSettings) -> discord.Embed:
    lines = (
        f"**Mod role:** {role_text(settings.mod_role_id)}",
        f"**Admin role:** {role_text(settings.admin_role_id)}",
        f"**Register role:** {role_text(settings.register_role_id)}",
        f"**Register channel:** {channel_text(settings.register_channel_id)}",
        f"**Match log channel:** {channel_text(settings.match_log_channel_id)}",
        f"**Self rename:** {on_or_off(settings.self_rename)}",
        f"**Match channels:** {on_or_off(settings.match_channels)}",
    )

    return info_embed("\n".join(lines), title=TITLE)


def selected_channel(
    guild: discord.Guild, channel_id: int | None
) -> list[discord.SelectDefaultValue]:
    """The channel to show as picked, if there is one and it still exists."""
    if channel_id is None or guild.get_channel(channel_id) is None:
        return []

    channel_type = discord.SelectDefaultValueType.channel
    return [discord.SelectDefaultValue(id=channel_id, type=channel_type)]


def picked_channel_id(select: ui.ChannelSelect[Any]) -> int | None:
    """The picked channel, or None if the select was cleared."""
    if not select.values:
        return None

    return select.values[0].id


class SettingsView(OwnedView):
    def __init__(
        self, services: Services, owner_id: int, guild: discord.Guild, settings: GuildSettings
    ) -> None:
        super().__init__(services, owner_id)
        self.guild = guild
        self.settings = settings
        self._update_items()

    @ui.select(
        cls=ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="Register channel",
        min_values=0,
    )
    async def register_channel(
        self, interaction: discord.Interaction, select: ui.ChannelSelect["SettingsView"]
    ) -> None:
        await self._save(interaction, register_channel_id=picked_channel_id(select))

    @ui.select(
        cls=ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="Match log channel",
        min_values=0,
    )
    async def match_log_channel(
        self, interaction: discord.Interaction, select: ui.ChannelSelect["SettingsView"]
    ) -> None:
        await self._save(interaction, match_log_channel_id=picked_channel_id(select))

    @ui.button()
    async def self_rename(
        self, interaction: discord.Interaction, _: ui.Button["SettingsView"]
    ) -> None:
        await self._save(interaction, self_rename=not self.settings.self_rename)

    @ui.button()
    async def match_channels(
        self, interaction: discord.Interaction, _: ui.Button["SettingsView"]
    ) -> None:
        await self._save(interaction, match_channels=not self.settings.match_channels)

    async def _save(
        self, interaction: discord.Interaction, **changes: Unpack[SettingsChanges]
    ) -> None:
        self.settings = await self.services.guilds.update(self.guild.id, **changes)
        self._update_items()

        await interaction.response.edit_message(embed=settings_embed(self.settings), view=self)

    def _update_items(self) -> None:
        """Make the menu match the saved settings."""
        settings = self.settings

        self.register_channel.default_values = selected_channel(
            self.guild, settings.register_channel_id
        )
        self.match_log_channel.default_values = selected_channel(
            self.guild, settings.match_log_channel_id
        )
        update_toggle(self.self_rename, "Self rename", settings.self_rename)
        update_toggle(self.match_channels, "Match channels", settings.match_channels)
