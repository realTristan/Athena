"""The look every message shares."""

from enum import IntEnum

import discord

SEPARATOR = " \u2503 "


class Colour(IntEnum):
    INFO = 0x0080FF
    SUCCESS = 0x2ECC71
    ERROR = 0xE74C3C


def info_embed(description: str | None = None, *, title: str | None = None) -> discord.Embed:
    return discord.Embed(title=title, description=description, colour=Colour.INFO)


def success_embed(description: str, *, title: str | None = None) -> discord.Embed:
    return discord.Embed(title=title, description=description, colour=Colour.SUCCESS)


def error_embed(description: str, *, title: str | None = None) -> discord.Embed:
    return discord.Embed(title=title, description=description, colour=Colour.ERROR)
