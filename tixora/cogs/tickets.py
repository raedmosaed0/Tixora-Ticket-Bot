"""/ticket commands: server setup, the panel and ticket management."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from .. import embeds
from ..branding import MAX_SUPPORT_ROLES, REASON_MAX
from ..errors import TixoraError
from ..permissions import (
    REQUIRED_BOT_PERMISSIONS,
    missing_permissions,
    require_admin,
    require_bot_permissions,
)
from ..responses import reply
from ..tickets.views import PanelView
from .configuration import LOG_PERMISSIONS, validate_channel, validate_support_role


class Tickets(commands.Cog):
    ticket = app_commands.Group(name="ticket", description="Tixora tickets", guild_only=True)

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _start(self, interaction: discord.Interaction) -> discord.Member:
        if not isinstance(interaction.user, discord.Member) or interaction.channel is None:
            raise TixoraError("This command can only be used inside a server.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        return interaction.user

    @ticket.command(name="setup", description="Set up Tixora or update its main settings")
    @app_commands.describe(
        log_channel="Private channel for ticket logs and transcripts",
        support_role="A role that can handle tickets",
        ticket_category="Category for new tickets (created automatically if omitted)",
    )
    async def setup_command(
        self,
        interaction: discord.Interaction,
        log_channel: discord.TextChannel | None = None,
        support_role: discord.Role | None = None,
        ticket_category: discord.CategoryChannel | None = None,
    ) -> None:
        require_admin(interaction)
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        db = self.bot.database
        require_bot_permissions(guild)
        settings = await db.get_settings(guild.id)

        # Validate everything before saving anything.
        current_log = guild.get_channel(settings.log_channel_id or 0)
        current_roles = [i for i in settings.support_role_ids if guild.get_role(i)]
        if log_channel is None and current_log is None:
            raise TixoraError("Choose a `log_channel` for the first setup.")
        if support_role is None and not current_roles:
            raise TixoraError("Choose a `support_role` for the first setup.")
        if log_channel is not None:
            validate_channel(log_channel, LOG_PERMISSIONS)
        new_role = support_role is not None and support_role.id not in settings.support_role_ids
        if support_role is not None:
            validate_support_role(support_role)
            if new_role and len(settings.support_role_ids) >= MAX_SUPPORT_ROLES:
                raise TixoraError(f"You can have at most {MAX_SUPPORT_ROLES} support roles.")
        if ticket_category is not None:
            missing = missing_permissions(
                ticket_category.permissions_for(guild.me), REQUIRED_BOT_PERMISSIONS
            )
            if missing:
                raise TixoraError(f"In that category I am missing: **{', '.join(missing)}**.")

        category = ticket_category or guild.get_channel(settings.ticket_category_id or 0)
        if not isinstance(category, discord.CategoryChannel):
            category = await guild.create_category(
                "Tixora Tickets",
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    guild.me: discord.PermissionOverwrite(view_channel=True, manage_channels=True),
                },
                reason=f"Tixora setup by {interaction.user}",
            )

        await db.set_ticket_category(guild.id, category.id)
        if log_channel is not None:
            await db.set_log_channel(guild.id, log_channel.id)
            current_log = log_channel
        failures = 0
        if support_role is not None:
            await db.add_support_role(guild.id, support_role.id)
            failures = await self.bot.service.sync_support_role(guild, support_role, grant=True)

        notes = ["Settings saved. Publish the ticket panel with `/ticket panel`."]
        if current_log.permissions_for(guild.default_role).view_channel:
            notes.append(
                f"⚠️ **Everyone can see {current_log.mention}.** Make it private, because "
                "it receives full ticket transcripts."
            )
        if failures:
            notes.append(f"⚠️ {failures} existing ticket(s) could not be updated.")
        await reply(interaction, embeds.success("\n\n".join(notes)))

    @ticket.command(name="panel", description="Publish the ticket panel")
    @app_commands.describe(
        image="The panel image (PNG, JPG, GIF or WEBP)",
        channel="Where to post the panel (defaults to this channel)",
    )
    async def panel(
        self,
        interaction: discord.Interaction,
        image: discord.Attachment,
        channel: discord.TextChannel | None = None,
    ) -> None:
        require_admin(interaction)
        guild = interaction.guild
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            raise TixoraError("Choose a normal text channel for the panel.")
        validate_channel(target, ("view_channel", "send_messages", "attach_files"))
        if image.content_type not in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            raise TixoraError("The panel image must be a PNG, JPG, GIF or WEBP file.")
        if image.size > guild.filesize_limit:
            raise TixoraError("That image is too large for this server.")
        settings = await self.bot.database.get_settings(guild.id)
        if not (
            guild.get_channel(settings.ticket_category_id or 0)
            and guild.get_channel(settings.log_channel_id or 0)
            and any(guild.get_role(i) for i in settings.support_role_ids)
        ):
            raise TixoraError("Run `/ticket setup` before publishing the panel.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        # Only the image and the category buttons: no embed and no text.
        await target.send(file=await image.to_file(), view=PanelView())
        await reply(interaction, embeds.success(f"Ticket panel published in {target.mention}."))

    @ticket.command(name="add", description="Add a member to this ticket (staff only)")
    async def add(self, interaction: discord.Interaction, member: discord.Member) -> None:
        actor = await self._start(interaction)
        result = await self.bot.service.add_member(interaction.channel, actor, member)
        await reply(interaction, embeds.success(result))

    @ticket.command(name="remove", description="Remove an added member from this ticket (staff only)")
    async def remove(self, interaction: discord.Interaction, member: discord.User) -> None:
        actor = await self._start(interaction)
        result = await self.bot.service.remove_member(interaction.channel, actor, member)
        await reply(interaction, embeds.success(result))

    @ticket.command(name="close", description="Close this ticket and save a transcript")
    @app_commands.describe(reason="Why the ticket is being closed")
    async def close(
        self,
        interaction: discord.Interaction,
        reason: app_commands.Range[str, 1, REASON_MAX] | None = None,
    ) -> None:
        actor = await self._start(interaction)
        result = await self.bot.service.close_ticket(interaction.channel, actor, reason or "")
        await reply(interaction, embeds.success(result))

    @ticket.command(name="reopen", description="Reopen this closed ticket")
    async def reopen(self, interaction: discord.Interaction) -> None:
        actor = await self._start(interaction)
        result = await self.bot.service.reopen_ticket(interaction.channel, actor)
        await reply(interaction, embeds.success(result))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Tickets(bot))
