"""Gateway event handlers that keep the database in step with Discord."""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

from .. import embeds
from ..branding import Color
from ..database import utcnow

log = logging.getLogger("tixora.events")


class Events(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._started_at = utcnow()
        self._reconciled = False

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        log.info(
            "Logged in as %s (ID %s) in %d server(s)",
            self.bot.user,
            self.bot.user.id,
            len(self.bot.guilds),
        )
        await self.bot.change_presence(
            activity=discord.Activity(type=discord.ActivityType.watching, name="support tickets")
        )
        # on_ready can fire again after reconnects; repair state only once.
        if not self._reconciled:
            self._reconciled = True
            await self.bot.service.reconcile(self.bot, self._started_at)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        db = self.bot.database
        settings = await db.get_settings(channel.guild.id)
        if channel.id == settings.log_channel_id:
            await db.set_log_channel(channel.guild.id, None)
            log.warning("Log channel deleted in server %s", channel.guild.id)
        if channel.id == settings.ticket_category_id:
            await db.set_ticket_category(channel.guild.id, None)
            log.warning("Ticket category deleted in server %s", channel.guild.id)
        await self.bot.service.handle_channel_deleted(channel.guild, channel.id)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        if await self.bot.database.remove_support_role(role.guild.id, role.id):
            log.warning("Support role %s deleted in server %s", role.id, role.guild.id)

    @commands.Cog.listener()
    async def on_raw_member_remove(self, payload: discord.RawMemberRemoveEvent) -> None:
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        ticket = await self.bot.database.get_active_ticket(guild.id, payload.user.id)
        if ticket is None or ticket.status != "open":
            return
        channel = guild.get_channel(ticket.channel_id or 0)
        if channel is None:
            return
        try:
            await channel.send(
                embed=embeds.base(
                    "👋 Ticket Owner Left",
                    f"<@{payload.user.id}> left the server. Staff may close this ticket.",
                    Color.WARNING,
                )
            )
        except discord.HTTPException as exc:
            log.warning("Could not post leave notice: %s", exc)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Events(bot))
