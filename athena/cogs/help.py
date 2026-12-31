"""The help menu, built from the commands themselves."""

from collections.abc import Iterable
from dataclasses import dataclass

import discord
from discord import ui
from discord.ext import commands

from athena.access import required_access, requires
from athena.bot import AthenaBot
from athena.context import GuildContext
from athena.domain.enums import Access
from athena.ui.embeds import SEPARATOR, info_embed
from athena.ui.owned_view import TimedView
from athena.ui.usage import AnyCommand, usage_line

MAX_DESCRIPTION_LENGTH = 4_096

PAGE_LEVELS = {
    "Player": (Access.PLAYER,),
    "Mod": (Access.MOD,),
    "Admin": (Access.ADMIN, Access.SERVER_ADMIN),
}
SERVER_ADMIN_NOTE = "(needs Administrator)"


@dataclass(frozen=True)
class HelpPage:
    title: str
    text: str

    def embed(self) -> discord.Embed:
        return info_embed(self.text, title=f"Help{SEPARATOR}{self.title}")


def is_runnable(command: AnyCommand) -> bool:
    """A bare group only explains itself, unless it has a fallback like `=reset`."""
    if isinstance(command, commands.HybridGroup):
        return command.fallback is not None

    return True


def help_line(command: AnyCommand, prefix: str) -> str:
    line = usage_line(command, prefix)

    if required_access(command) is Access.SERVER_ADMIN:
        return f"{line} {SERVER_ADMIN_NOTE}"

    return line


def split_lines(lines: Iterable[str]) -> list[str]:
    """Join lines into texts that each fit in one embed."""
    texts: list[str] = []

    for line in lines:
        if texts and len(texts[-1]) + len(line) + 1 <= MAX_DESCRIPTION_LENGTH:
            texts[-1] += f"\n{line}"
        else:
            texts.append(line)

    return texts


def build_pages(all_commands: Iterable[AnyCommand], prefix: str) -> list[HelpPage]:
    runnable = [command for command in all_commands if is_runnable(command)]
    runnable.sort(key=lambda command: command.qualified_name)
    pages = []

    for title, levels in PAGE_LEVELS.items():
        lines = [
            help_line(command, prefix) for command in runnable if required_access(command) in levels
        ]

        for number, text in enumerate(split_lines(lines), start=1):
            page_title = title if number == 1 else f"{title} {number}"
            pages.append(HelpPage(page_title, text))

    return pages


class HelpView(TimedView):
    def __init__(self, pages: list[HelpPage]) -> None:
        super().__init__()
        self.pages = {page.title: page for page in pages}

        for page in pages:
            self.choose_page.add_option(label=page.title)

    @ui.select(placeholder="Pick a page")
    async def choose_page(
        self, interaction: discord.Interaction, select: ui.Select["HelpView"]
    ) -> None:
        page = self.pages[select.values[0]]
        await interaction.response.edit_message(embed=page.embed(), view=self)


class HelpCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.bot = bot

    @commands.hybrid_command(description="Show what I can do")
    @requires(Access.PLAYER)
    async def help(self, ctx: GuildContext) -> None:
        pages = build_pages(self.bot.walk_commands(), self.bot.prefix)
        view = HelpView(pages)

        view.message = await ctx.send(embed=pages[0].embed(), view=view, ephemeral=True)


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(HelpCog(bot))
