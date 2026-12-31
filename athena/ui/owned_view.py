"""Views that clean up after themselves, and menus only one person can use."""

import logging
from typing import Any

import discord
from discord import ui

from athena.access import check_access
from athena.discord_errors import DISCORD_ERRORS
from athena.domain.enums import Access
from athena.errors import AthenaError
from athena.services.container import Services
from athena.ui.interaction_errors import reply_to_error

logger = logging.getLogger(__name__)

NOT_YOUR_MENU = "Only the person who opened this menu can use it."


class TimedView(ui.View):
    """Greys itself out once it stops working. Set `message` after sending it."""

    message: discord.Message | None = None

    async def on_timeout(self) -> None:
        for item in self.children:
            if isinstance(item, ui.Button | ui.Select | ui.ChannelSelect):
                item.disabled = True

        if self.message is None:
            return

        try:
            await self.message.edit(view=self)
        except DISCORD_ERRORS as error:
            logger.info("Couldn't disable an old menu: %s", error)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: ui.Item[Any], /
    ) -> None:
        await reply_to_error(interaction, error)


async def check_menu_access(
    services: Services, interaction: discord.Interaction, owner_id: int
) -> None:
    """Check on every click, because the owner could've lost the admin role since."""
    member = interaction.user

    if member.id != owner_id or not isinstance(member, discord.Member):
        raise AthenaError(NOT_YOUR_MENU)

    await check_access(services, member, Access.ADMIN)


class OwnedView(TimedView):
    """A settings menu for the admin who opened it."""

    def __init__(self, services: Services, owner_id: int) -> None:
        super().__init__()
        self.services = services
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        await check_menu_access(self.services, interaction, self.owner_id)
        return True
