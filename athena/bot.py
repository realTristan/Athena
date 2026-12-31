"""The bot itself: startup, shutdown and the checks every command shares."""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from athena.config import Config
from athena.context import GuildContext
from athena.database.connection import Database
from athena.services.container import build_services
from athena.ui.match_buttons import MatchButton
from athena.ui.queue_panel import QueueButton

logger = logging.getLogger(__name__)

EXTENSIONS = (
    "athena.cogs.bans",
    "athena.cogs.elo_roles",
    "athena.cogs.errors",
    "athena.cogs.events",
    "athena.cogs.help",
    "athena.cogs.lobbies",
    "athena.cogs.matches",
    "athena.cogs.parties",
    "athena.cogs.players",
    "athena.cogs.queue",
    "athena.cogs.settings",
    "athena.cogs.stats",
)

PERSISTENT_BUTTONS = (QueueButton, MatchButton)

COMMANDS_PER_COOLDOWN = 1
COOLDOWN_SECONDS = 1.0


def build_intents() -> discord.Intents:
    """Only what Athena needs: server info, members and message text."""
    intents = discord.Intents.none()
    intents.guilds = True
    intents.members = True
    intents.guild_messages = True
    intents.message_content = True

    return intents


class AthenaBot(commands.Bot):
    def __init__(self, config: Config) -> None:
        super().__init__(
            command_prefix=config.command_prefix,
            help_command=None,
            intents=build_intents(),
            allowed_mentions=discord.AllowedMentions.none(),
            allowed_contexts=app_commands.AppCommandContext(guild=True),
            allowed_installs=app_commands.AppInstallationType(guild=True),
            case_insensitive=True,
        )
        self.prefix = config.command_prefix
        self.database = Database(config.database_url.get_secret_value())
        self.services = build_services(self.database)
        self._cooldowns: commands.CooldownMapping[discord.Message] = (
            commands.CooldownMapping.from_cooldown(
                COMMANDS_PER_COOLDOWN, COOLDOWN_SECONDS, commands.BucketType.member
            )
        )
        self.add_check(self._check_in_server, call_once=True)
        self.add_check(self._check_cooldown, call_once=True)

    async def setup_hook(self) -> None:
        """Runs once, before Athena connects."""
        await self.database.create_tables()

        for extension in EXTENSIONS:
            await self.load_extension(extension)

        self.add_dynamic_items(*PERSISTENT_BUTTONS)

        synced = await self.tree.sync()
        logger.info("Synced %s slash commands.", len(synced))

    async def close(self) -> None:
        await super().close()
        await self.database.close()

    async def _check_in_server(self, ctx: GuildContext) -> bool:
        if ctx.guild is None:
            raise commands.NoPrivateMessage

        return True

    async def _check_cooldown(self, ctx: GuildContext) -> bool:
        cooldown = self._cooldowns.get_bucket(ctx.message)

        if cooldown is None:
            return True

        retry_after = cooldown.update_rate_limit()

        if retry_after:
            raise commands.CommandOnCooldown(cooldown, retry_after, commands.BucketType.member)

        return True
