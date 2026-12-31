"""Buttons that turn a setting on or off."""

from typing import Any

import discord
from discord import ui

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
