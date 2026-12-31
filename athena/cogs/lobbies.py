"""Setting up lobbies and their maps."""

from discord import app_commands
from discord.ext import commands
from discord.utils import escape_markdown

from athena.access import requires
from athena.bot import AthenaBot
from athena.constants import MAX_LOBBIES_PER_GUILD
from athena.context import GuildContext
from athena.domain.enums import Access
from athena.ui.buttons import queue_panel
from athena.ui.embeds import info_embed, success_embed
from athena.ui.lobby_views import LobbyView, lobby_embed
from athena.ui.usage import send_group_usage

NO_LOBBIES = "There aren't any lobbies yet."
NO_MAPS = "This lobby doesn't have any maps yet."


class LobbiesCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.bot = bot
        self.services = bot.services

    @commands.hybrid_group(invoke_without_command=True, description="Set up and look at lobbies")
    @requires(Access.PLAYER)
    async def lobby(self, ctx: GuildContext) -> None:
        await send_group_usage(ctx)

    @lobby.command(name="add", aliases=["create"], description="Turn this channel into a lobby")
    @requires(Access.ADMIN)
    async def add(self, ctx: GuildContext) -> None:
        lobby_count = await self.services.lobbies.create(ctx.guild.id, ctx.channel.id)

        message = f"This channel's a lobby now ({lobby_count}/{MAX_LOBBIES_PER_GUILD})."
        await ctx.send(embed=success_embed(message))

    @lobby.command(
        name="delete", aliases=["del", "remove"], description="Stop using this channel as a lobby"
    )
    @requires(Access.ADMIN)
    async def delete(self, ctx: GuildContext) -> None:
        await self.services.lobbies.delete(ctx.guild.id, ctx.channel.id)

        await ctx.send(embed=success_embed("This channel isn't a lobby anymore."))

    @lobby.command(name="show", aliases=["list"], description="Show every lobby")
    @requires(Access.PLAYER)
    async def show(self, ctx: GuildContext) -> None:
        lobbies = await self.services.lobbies.all(ctx.guild.id)
        lines = [
            f"<#{lobby.channel_id}>"
            for lobby in lobbies
            if ctx.guild.get_channel_or_thread(lobby.channel_id) is not None
        ]

        await ctx.send(embed=info_embed("\n".join(lines) or NO_LOBBIES, title="Lobbies"))

    @lobby.command(name="info", description="Show this lobby's settings")
    @requires(Access.PLAYER)
    async def info(self, ctx: GuildContext) -> None:
        lobby = await self.services.lobbies.get(ctx.guild.id, ctx.channel.id)

        await ctx.send(embed=lobby_embed(lobby))

    @lobby.command(
        name="settings", aliases=["sets", "options"], description="Change this lobby's settings"
    )
    @requires(Access.ADMIN)
    async def settings(self, ctx: GuildContext) -> None:
        lobby = await self.services.lobbies.get(ctx.guild.id, ctx.channel.id)
        view = LobbyView(self.services, ctx.author.id, lobby)

        view.message = await ctx.send(embed=lobby_embed(lobby), view=view)

    @lobby.command(name="panel", description="Post the queue with join and leave buttons")
    @requires(Access.ADMIN)
    async def panel(self, ctx: GuildContext) -> None:
        update = await self.services.queues.show(ctx.guild.id, ctx.channel.id)
        embed, view = queue_panel(update, ctx.bot.prefix)

        await ctx.send(embed=embed, view=view)

    @commands.hybrid_command(description="Add a map to this lobby")
    @app_commands.describe(name="The map's name")
    @requires(Access.ADMIN)
    async def addmap(self, ctx: GuildContext, *, name: str) -> None:
        map_name = await self.services.lobbies.add_map(ctx.guild.id, ctx.channel.id, name)

        message = f"**{escape_markdown(map_name)}** is in the map pool now."
        await ctx.send(embed=success_embed(message))

    @commands.hybrid_command(
        aliases=["removemap", "deletemap"], description="Remove a map from this lobby"
    )
    @app_commands.describe(name="The map's name")
    @requires(Access.ADMIN)
    async def delmap(self, ctx: GuildContext, *, name: str) -> None:
        map_name = await self.services.lobbies.remove_map(ctx.guild.id, ctx.channel.id, name)

        message = f"**{escape_markdown(map_name)}** isn't in the map pool anymore."
        await ctx.send(embed=success_embed(message))

    @commands.hybrid_command(description="Show this lobby's maps")
    @requires(Access.PLAYER)
    async def maps(self, ctx: GuildContext) -> None:
        lobby = await self.services.lobbies.get(ctx.guild.id, ctx.channel.id)
        map_list = escape_markdown("\n".join(lobby.map_names))

        await ctx.send(embed=info_embed(map_list or NO_MAPS, title="Maps"))


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(LobbiesCog(bot))
