"""/ticket-settings commands for server administrators (setup and panel live in /ticket)."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from .. import embeds
from ..branding import MAX_SUPPORT_ROLES
from ..errors import TixoraError
from ..permissions import (
    REQUIRED_BOT_PERMISSIONS,
    missing_permissions,
    require_admin,
    require_bot_permissions,
)
from ..responses import reply

LOG_PERMISSIONS = ("view_channel", "send_messages", "embed_links", "attach_files")


def validate_support_role(role: discord.Role) -> None:
    if role.is_default():
        raise TixoraError("`@everyone` cannot be a support role.")
    if role.managed:
        raise TixoraError("Roles managed by bots or integrations cannot be support roles.")


def validate_channel(channel: discord.TextChannel, required: tuple[str, ...]) -> None:
    missing = missing_permissions(channel.permissions_for(channel.guild.me), required)
    if missing:
        raise TixoraError(f"In {channel.mention} I am missing: **{', '.join(missing)}**.")


class Configuration(commands.Cog):
    settings_group = app_commands.Group(
        name="ticket-settings",
        description="Manage the ticket system settings",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @settings_group.command(name="add-role", description="Add a support role")
    async def add_role(self, interaction: discord.Interaction, role: discord.Role) -> None:
        require_admin(interaction)
        validate_support_role(role)
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        require_bot_permissions(guild)
        settings = await self.bot.database.get_settings(guild.id)
        if role.id in settings.support_role_ids:
            raise TixoraError(f"{role.mention} is already a support role.")
        if len(settings.support_role_ids) >= MAX_SUPPORT_ROLES:
            raise TixoraError(f"You can have at most {MAX_SUPPORT_ROLES} support roles.")
        await self.bot.database.add_support_role(guild.id, role.id)
        failures = await self.bot.service.sync_support_role(guild, role, grant=True)
        note = f"\n⚠️ {failures} existing ticket(s) could not be updated." if failures else ""
        await reply(interaction, embeds.success(f"{role.mention} can now handle tickets.{note}"))

    @settings_group.command(name="remove-role", description="Remove a support role")
    async def remove_role(self, interaction: discord.Interaction, role: discord.Role) -> None:
        require_admin(interaction)
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        if not await self.bot.database.remove_support_role(guild.id, role.id):
            raise TixoraError(f"{role.mention} is not a support role.")
        failures = await self.bot.service.sync_support_role(guild, role, grant=False)
        note = (
            f"\n⚠️ {failures} existing ticket(s) could not be updated. Remove access manually."
            if failures
            else ""
        )
        await reply(interaction, embeds.success(f"Removed {role.mention} from support roles.{note}"))

    @settings_group.command(name="view", description="Show the current settings and any problems")
    async def view(self, interaction: discord.Interaction) -> None:
        require_admin(interaction)
        guild = interaction.guild
        settings = await self.bot.database.get_settings(guild.id)
        category = guild.get_channel(settings.ticket_category_id or 0)
        log_channel = guild.get_channel(settings.log_channel_id or 0)
        roles = [r.mention for r in (guild.get_role(i) for i in settings.support_role_ids) if r]

        embed = embeds.info("⚙️ Tixora Settings", "")
        embed.add_field(name="Ticket category", value=category.name if category else "❌ Not set")
        embed.add_field(name="Log channel", value=log_channel.mention if log_channel else "❌ Not set")
        embed.add_field(name="Support roles", value=" ".join(roles) or "❌ Not set", inline=False)

        problems = []
        missing = missing_permissions(guild.me.guild_permissions, REQUIRED_BOT_PERMISSIONS)
        if missing:
            problems.append(f"Missing server permissions: {', '.join(missing)}")
        if log_channel:
            missing = missing_permissions(log_channel.permissions_for(guild.me), LOG_PERMISSIONS)
            if missing:
                problems.append(f"Missing in log channel: {', '.join(missing)}")
            if log_channel.permissions_for(guild.default_role).view_channel:
                problems.append("The log channel is visible to everyone.")
        embed.add_field(name="Health", value="\n".join(problems) or "✅ No problems found", inline=False)
        await reply(interaction, embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Configuration(bot))