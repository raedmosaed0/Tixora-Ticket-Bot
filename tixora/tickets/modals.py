"""Discord modals for opening and closing tickets."""

from __future__ import annotations

import discord

from .. import embeds
from ..branding import (
    DESCRIPTION_MAX,
    DESCRIPTION_MIN,
    REASON_MAX,
    SUBJECT_MAX,
    SUBJECT_MIN,
    TicketCategory,
)
from ..errors import TixoraError
from ..responses import handle_error, reply


class BaseModal(discord.ui.Modal):
    """A form that only works for the person it was opened for, once, in its own channel."""

    def __init__(
        self, *, title: str, timeout: float, owner_id: int, channel_id: int | None = None
    ) -> None:
        super().__init__(title=title, timeout=timeout)
        self.owner_id = owner_id
        self.channel_id = channel_id
        self._used = False

    def claim_submission(self, interaction: discord.Interaction) -> None:
        """Validate and consume the submission. Call first in on_submit."""
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            raise TixoraError("This can only be used inside a server.")
        if interaction.user.id != self.owner_id:
            raise TixoraError("This form belongs to someone else.")
        if self.channel_id is not None and interaction.channel_id != self.channel_id:
            raise TixoraError("This form is not valid in this channel.")
        if self._used:
            raise TixoraError("This form was already submitted.")
        interaction.client.service.throttle("modal", interaction.user.id, per=3.0)
        self._used = True

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        await handle_error(interaction, error)


class TicketModal(BaseModal):
    def __init__(self, category: TicketCategory, *, owner_id: int) -> None:
        super().__init__(title=f"{category.label} Ticket"[:45], timeout=900, owner_id=owner_id)
        self.category = category
        self.subject = discord.ui.TextInput(
            label="Subject",
            placeholder="A short summary of your request",
            min_length=SUBJECT_MIN,
            max_length=SUBJECT_MAX,
        )
        self.details = discord.ui.TextInput(
            label="Description",
            style=discord.TextStyle.paragraph,
            placeholder="Tell us what happened. Never share passwords or card numbers.",
            min_length=DESCRIPTION_MIN,
            max_length=DESCRIPTION_MAX,
        )
        self.add_item(self.subject)
        self.add_item(self.details)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        self.claim_submission(interaction)
        await interaction.response.defer(ephemeral=True, thinking=True)
        channel = await interaction.client.service.create_ticket(
            interaction.user, self.category.key, self.subject.value, self.details.value
        )
        await reply(interaction, embeds.success(f"Your ticket is ready: {channel.mention}"))


class CloseModal(BaseModal):
    def __init__(self, *, owner_id: int, channel_id: int, ticket_id: int) -> None:
        super().__init__(
            title="Close Ticket", timeout=300, owner_id=owner_id, channel_id=channel_id
        )
        self.ticket_id = ticket_id
        self.reason = discord.ui.TextInput(
            label="Reason (optional)",
            style=discord.TextStyle.paragraph,
            placeholder="Submit to close this ticket",
            required=False,
            max_length=REASON_MAX,
        )
        self.add_item(self.reason)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        self.claim_submission(interaction)
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await interaction.client.service.close_ticket(
            interaction.channel,
            interaction.user,
            self.reason.value,
            expected_ticket_id=self.ticket_id,
        )
        await reply(interaction, embeds.success(result))