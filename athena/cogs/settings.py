"""Server settings, and the roles that decide who can do what."""

import discord
from discord import app_commands
from discord.ext import commands

from athena.access import check_assignable, requires
from athena.bot import AthenaBot
from athena.context import GuildContext
from athena.domain.enums import Access
from athena.errors import AthenaError
from athena.services.guilds import SettingsChanges
from athena.ui.embeds import info_embed, success_embed
from athena.ui.settings_views import SettingsView, role_text, settings_embed
from athena.ui.usage import send_group_usage

SET_ALIASES = ["add", "create"]
SHOW_ALIASES = ["info"]
DELETE_ALIASES = ["del", "remove", "reset"]

EVERYONE_REFUSED = "You can't use @everyone for that, because then anyone could use those commands."


def check_staff_role(role: discord.Role) -> None:
    if role.is_default():
        raise AthenaError(EVERYONE_REFUSED)


class SettingsCog(commands.Cog):
    def __init__(self, bot: AthenaBot) -> None:
        self.services = bot.services

    @commands.hybrid_command(aliases=["options", "sets"], description="Change the server settings")
    @requires(Access.ADMIN)
    async def settings(self, ctx: GuildContext) -> None:
        settings = await self.services.guilds.settings(ctx.guild.id)
        view = SettingsView(self.services, ctx.author.id, ctx.guild, settings)

        view.message = await ctx.send(embed=settings_embed(settings), view=view)

    @commands.hybrid_group(
        invoke_without_command=True, description="The role that can use mod commands"
    )
    @requires(Access.SERVER_ADMIN)
    async def modrole(self, ctx: GuildContext) -> None:
        await send_group_usage(ctx)

    @modrole.command(name="set", aliases=SET_ALIASES, description="Set the mod role")
    @app_commands.describe(role="Who can use mod commands")
    @requires(Access.SERVER_ADMIN)
    async def set_modrole(self, ctx: GuildContext, role: discord.Role) -> None:
        check_staff_role(role)
        changes = SettingsChanges(mod_role_id=role.id)
        await self._save(ctx, changes, f"{role.mention} is the mod role now.")

    @modrole.command(name="show", aliases=SHOW_ALIASES, description="Show the mod role")
    @requires(Access.SERVER_ADMIN)
    async def show_modrole(self, ctx: GuildContext) -> None:
        settings = await self.services.guilds.settings(ctx.guild.id)
        await self._show_role(ctx, "Mod role", settings.mod_role_id)

    @modrole.command(name="delete", aliases=DELETE_ALIASES, description="Stop using a mod role")
    @requires(Access.SERVER_ADMIN)
    async def delete_modrole(self, ctx: GuildContext) -> None:
        changes = SettingsChanges(mod_role_id=None)
        await self._save(ctx, changes, "There's no mod role anymore.")

    @commands.hybrid_group(
        invoke_without_command=True, description="The role that can use admin commands"
    )
    @requires(Access.SERVER_ADMIN)
    async def adminrole(self, ctx: GuildContext) -> None:
        await send_group_usage(ctx)

    @adminrole.command(name="set", aliases=SET_ALIASES, description="Set the admin role")
    @app_commands.describe(role="Who can use admin commands")
    @requires(Access.SERVER_ADMIN)
    async def set_adminrole(self, ctx: GuildContext, role: discord.Role) -> None:
        check_staff_role(role)
        changes = SettingsChanges(admin_role_id=role.id)
        await self._save(ctx, changes, f"{role.mention} is the admin role now.")

    @adminrole.command(name="show", aliases=SHOW_ALIASES, description="Show the admin role")
    @requires(Access.SERVER_ADMIN)
    async def show_adminrole(self, ctx: GuildContext) -> None:
        settings = await self.services.guilds.settings(ctx.guild.id)
        await self._show_role(ctx, "Admin role", settings.admin_role_id)

    @adminrole.command(
        name="delete", aliases=DELETE_ALIASES, description="Stop using an admin role"
    )
    @requires(Access.SERVER_ADMIN)
    async def delete_adminrole(self, ctx: GuildContext) -> None:
        changes = SettingsChanges(admin_role_id=None)
        await self._save(ctx, changes, "There's no admin role anymore.")

    @commands.hybrid_group(
        invoke_without_command=True, description="The role players get when they register"
    )
    @requires(Access.SERVER_ADMIN)
    async def regrole(self, ctx: GuildContext) -> None:
        await send_group_usage(ctx)

    @regrole.command(name="set", aliases=SET_ALIASES, description="Set the register role")
    @app_commands.describe(role="The role to give to new players")
    @requires(Access.SERVER_ADMIN)
    async def set_regrole(self, ctx: GuildContext, role: discord.Role) -> None:
        check_assignable(role, ctx.author)
        changes = SettingsChanges(register_role_id=role.id)
        await self._save(ctx, changes, f"New players get {role.mention} now.")

    @regrole.command(name="show", aliases=SHOW_ALIASES, description="Show the register role")
    @requires(Access.SERVER_ADMIN)
    async def show_regrole(self, ctx: GuildContext) -> None:
        settings = await self.services.guilds.settings(ctx.guild.id)
        await self._show_role(ctx, "Register role", settings.register_role_id)

    @regrole.command(
        name="delete", aliases=DELETE_ALIASES, description="Stop giving a role to new players"
    )
    @requires(Access.SERVER_ADMIN)
    async def delete_regrole(self, ctx: GuildContext) -> None:
        changes = SettingsChanges(register_role_id=None)
        await self._save(ctx, changes, "New players don't get a role anymore.")

    async def _save(self, ctx: GuildContext, changes: SettingsChanges, message: str) -> None:
        await self.services.guilds.update(ctx.guild.id, **changes)
        await ctx.send(embed=success_embed(message))

    async def _show_role(self, ctx: GuildContext, name: str, role_id: int | None) -> None:
        await ctx.send(embed=info_embed(f"**{name}:** {role_text(role_id)}"))


async def setup(bot: AthenaBot) -> None:
    await bot.add_cog(SettingsCog(bot))
