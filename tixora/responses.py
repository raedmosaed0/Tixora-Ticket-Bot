"""Safe interaction replies and central error handling."""

from __future__ import annotations

import logging

import discord
from discord import app_commands

from . import embeds
from .errors import TixoraError

log = logging.getLogger("tixora.errors")


async def reply(interaction: discord.Interaction, embed: discord.Embed, **kwargs) -> None:
    """Send a private reply whether or not the interaction was already acknowledged."""
    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True, **kwargs)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True, **kwargs)
    except discord.HTTPException as exc:
        # The channel may have been deleted or the interaction may have expired.
        log.debug("Could not reply to interaction: %s", exc)


async def handle_error(interaction: discord.Interaction, error: Exception) -> None:
    if isinstance(error, app_commands.CommandInvokeError):
        error = error.original

    if isinstance(error, TixoraError):
        message = str(error)
    elif isinstance(error, app_commands.CheckFailure):
        message = "You do not have permission to use this command."
    elif isinstance(error, app_commands.TransformerError):
        message = "That value is not valid. Please pick one from the list Discord suggests."
    elif isinstance(error, discord.Forbidden):
        message = (
            "Discord blocked that action. Check my permissions and make sure my role "
            "can manage the relevant channels."
        )
        log.warning("Forbidden: %s", error)
    elif isinstance(error, discord.HTTPException):
        message = "Discord could not complete that request. Please try again in a moment."
        log.warning("Discord API error: %s", error)
    else:
        message = "An unexpected error occurred. It has been logged for the bot owner."
        log.error("Unhandled interaction error", exc_info=error)

    await reply(interaction, embeds.error(message))
