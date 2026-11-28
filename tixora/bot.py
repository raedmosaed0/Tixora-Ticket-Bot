"""The Tixora bot client."""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from .config import Config
from .database import Database
from .responses import handle_error
from .tickets.service import TicketService
from .tickets.views import ClosedTicketView, OpenTicketView, PanelView

log = logging.getLogger("tixora")

EXTENSIONS = ("tixora.cogs.configuration", "tixora.cogs.tickets", "tixora.cogs.events")


class TixoraBot(commands.Bot):
    def __init__(self, config: Config) -> None:
        intents = discord.Intents.default()
        intents.members = True  # privileged: member lookups and leave notices
        intents.message_content = True  # privileged: message text in transcripts
        super().__init__(
            command_prefix=commands.when_mentioned,  # slash commands only
            help_command=None,
            intents=intents,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.config = config
        self.database = Database(config.database_path)
        self.service = TicketService(self.database, config.transcript_dir)

    async def setup_hook(self) -> None:
        await self.database.connect()

        # Re-register persistent views so buttons on old messages keep working.
        for view in (PanelView(), OpenTicketView(), ClosedTicketView()):
            self.add_view(view)

        for extension in EXTENSIONS:
            await self.load_extension(extension)

        self.tree.on_error = self.on_app_command_error

        try:
            if self.config.dev_guild_id:
                guild = discord.Object(self.config.dev_guild_id)
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)
                log.info("Synced %d command group(s) to the development server", len(synced))
            else:
                synced = await self.tree.sync()
                log.info("Synced %d command group(s) globally", len(synced))
        except discord.HTTPException:
            log.exception("Command sync failed. Existing commands and buttons still work.")

    async def on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        await handle_error(interaction, error)

    async def on_message(self, message: discord.Message) -> None:
        """Tixora has no text commands."""

    async def close(self) -> None:
        try:
            await super().close()
        finally:
            await self.database.close()
