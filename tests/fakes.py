"""Stand-ins for Discord objects. They pass isinstance checks, and async methods can be awaited."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import discord
from discord.ext import commands

from athena.services.container import Services
from athena.services.lobbies import LobbyNumbers

GUILD_ID = 100
LOBBY_ID = 200
LOG_CHANNEL_ID = 300
CATEGORY_ID = 400
MOD_ROLE_ID = 500

PLAYER_IDS = (1, 2, 3, 4)


def http_error(
    error_class: type[discord.HTTPException] = discord.Forbidden, status: int = 403
) -> discord.HTTPException:
    """The error discord.py raises when Discord refuses something."""
    return error_class(MagicMock(status=status, reason="Refused"), "Refused")


def make_role(role_id: int) -> MagicMock:
    role = MagicMock(spec=discord.Role)
    role.id = role_id
    role.mention = f"<@&{role_id}>"
    return role


def make_guild(guild_id: int = GUILD_ID) -> MagicMock:
    """A server. `make_member` and `add_channel` fill it."""
    members: dict[int, MagicMock] = {}
    channels: dict[int, MagicMock] = {}

    guild = MagicMock(spec=discord.Guild)
    guild.id = guild_id
    guild.fake_members = members
    guild.fake_channels = channels
    guild.get_member.side_effect = members.get
    guild.get_channel.side_effect = channels.get
    guild.get_channel_or_thread.side_effect = channels.get
    guild.default_role = make_role(guild_id)
    guild.me = make_member(guild, 999)
    return guild


def make_member(
    guild: MagicMock,
    user_id: int,
    *,
    roles: tuple[MagicMock, ...] = (),
    administrator: bool = False,
    bot: bool = False,
) -> MagicMock:
    member = MagicMock(spec=discord.Member)
    member.id = user_id
    member.guild = guild
    member.roles = list(roles)
    member.bot = bot
    member.nick = None
    member.name = f"player{user_id}"
    member.global_name = f"Player {user_id}"
    member.display_name = member.global_name
    member.mention = f"<@{user_id}>"
    member.guild_permissions = discord.Permissions(administrator=administrator)

    guild.fake_members[user_id] = member
    return member


def add_channel(
    guild: MagicMock, channel_id: int, channel_class: type[Any] = discord.TextChannel
) -> MagicMock:
    channel = MagicMock(spec=channel_class)
    channel.id = channel_id
    channel.guild = guild
    channel.mention = f"<#{channel_id}>"

    guild.fake_channels[channel_id] = channel
    return channel


def make_bot(services: Services) -> MagicMock:
    bot = MagicMock(spec=commands.Bot)
    bot.services = services
    bot.prefix = "="
    return bot


def make_context(services: Services, author: MagicMock, *, channel_id: int = LOBBY_ID) -> MagicMock:
    ctx = MagicMock(spec=commands.Context)
    ctx.bot = make_bot(services)
    ctx.author = author
    ctx.guild = author.guild
    ctx.me = author.guild.me
    ctx.channel = author.guild.get_channel(channel_id) or add_channel(author.guild, channel_id)
    return ctx


def make_interaction(services: Services, user: MagicMock) -> MagicMock:
    """An interaction that counts as responded to after its first response."""
    interaction = MagicMock(spec=discord.Interaction)
    interaction.client = make_bot(services)
    interaction.user = user
    interaction.guild = user.guild
    interaction.followup = MagicMock(spec=discord.Webhook)
    interaction.response = MagicMock(spec=discord.InteractionResponse)

    state = SimpleNamespace(done=False)

    async def respond(*_args: Any, **_kwargs: Any) -> None:
        state.done = True

    interaction.response.is_done.side_effect = lambda: state.done

    for method in ("defer", "send_message", "edit_message", "send_modal"):
        getattr(interaction.response, method).side_effect = respond

    return interaction


def add_category(guild: MagicMock, channel_count: int = 3) -> MagicMock:
    """A category with channels in it, which `create_category` also returns."""
    category = add_channel(guild, CATEGORY_ID, discord.CategoryChannel)
    category.channels = [
        MagicMock(spec=discord.TextChannel, id=CATEGORY_ID + index + 1)
        for index in range(channel_count)
    ]
    guild.create_category.return_value = category
    return category


async def make_lobby(services: Services, *, pick_teams: bool = False) -> None:
    """A lobby for four, with every test player registered."""
    await services.lobbies.create(GUILD_ID, LOBBY_ID)
    await services.lobbies.update_numbers(
        GUILD_ID, LOBBY_ID, LobbyNumbers(queue_size=4, party_size=2, win_elo=5, loss_elo=2)
    )
    await services.lobbies.update_switches(GUILD_ID, LOBBY_ID, pick_teams=pick_teams)

    for user_id in PLAYER_IDS:
        await services.players.register(GUILD_ID, user_id, f"Player {user_id}")


async def queue_players(services: Services, user_ids: tuple[int, ...]) -> None:
    for user_id in user_ids:
        await services.queues.join(GUILD_ID, LOBBY_ID, user_id)


def field_value(embed: discord.Embed, name: str) -> str:
    """The text of an embed's field."""
    return next(field.value or "" for field in embed.fields if field.name == name)


def sent_embed(send: Any) -> discord.Embed:
    """The embed from the latest call to a send or edit method."""
    embed: discord.Embed = send.await_args.kwargs["embed"]
    return embed
