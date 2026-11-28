"""Button views.

The panel and ticket views are persistent: they have no timeout and use fixed
custom IDs. All state is looked up in the database from the channel ID, so the
buttons keep working after a restart.
"""

from __future__ import annotations

import discord

from .. import embeds
from ..branding import CATEGORIES, TicketCategory
from ..errors import TixoraError
from ..responses import handle_error, reply
from .modals import CloseModal


class BaseView(discord.ui.View):
    """Shared guard for every view.

    * only works inside a server, for real members;
    * private menus (``owner_id`` set) only answer to the person they were made for;
    * each user is throttled so buttons cannot be spammed.
    """

    owner_id: int | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            raise TixoraError("This can only be used inside a server.")
        if self.owner_id is not None and interaction.user.id != self.owner_id:
            raise TixoraError("This menu belongs to someone else.")
        interaction.client.service.throttle("ui", interaction.user.id, per=1.0)
        return True

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ) -> None:
        await handle_error(interaction, error)


class CategoryButton(discord.ui.Button):
    def __init__(self, category: TicketCategory) -> None:
        super().__init__(
            label=category.label,
            emoji=category.emoji,
            style=discord.ButtonStyle.secondary,
            custom_id=f"tixora:panel:{category.key}",
        )
        self.category = category

    async def callback(self, interaction: discord.Interaction) -> None:
        if not isinstance(interaction.user, discord.Member):
            raise TixoraError("Tickets can only be opened inside a server.")
        # No form: the ticket opens right away in the section of the clicked button.
        await interaction.response.defer(ephemeral=True, thinking=True)
        channel = await interaction.client.service.create_ticket(
            interaction.user, self.category.key
        )
        await reply(interaction, embeds.success(f"Your ticket is ready: {channel.mention}"))


class PanelView(BaseView):
    def __init__(self) -> None:
        super().__init__(timeout=None)
        for category in CATEGORIES.values():
            self.add_item(CategoryButton(category))


def _source_id(interaction: discord.Interaction) -> int | None:
    """The message a persistent button was clicked on."""
    return interaction.message.id if interaction.message else None


async def start_close(
    interaction: discord.Interaction, *, expected_ticket_id: int | None = None
) -> None:
    """Open the close form, or show the recovery buttons if it is already closed."""
    ticket = await interaction.client.service.check_can_manage(
        interaction.channel,
        interaction.user,
        expected_ticket_id=expected_ticket_id,
        action="close",
    )
    if ticket.status == "closed":
        # Recovery path, for example if the bot stopped halfway through closing.
        await reply(
            interaction,
            embeds.info("🔒 Already closed", "Use the buttons below."),
            view=ClosedTicketView(),
        )
        return
    await interaction.response.send_modal(
        CloseModal(
            owner_id=interaction.user.id,
            channel_id=interaction.channel.id,
            ticket_id=ticket.id,
        )
    )


class TicketOptionsView(BaseView):
    """Private menu opened by the "Ticket Options" button. Not persistent on purpose."""

    def __init__(self, *, owner_id: int, ticket_id: int) -> None:
        super().__init__(timeout=120)
        self.owner_id = owner_id
        self.ticket_id = ticket_id

    @discord.ui.button(label="Close Ticket", emoji="🔒", style=discord.ButtonStyle.danger)
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await start_close(interaction, expected_ticket_id=self.ticket_id)


class OpenTicketView(BaseView):
    def __init__(self, *, claimed: bool = False) -> None:
        super().__init__(timeout=None)
        if claimed:
            self.claim.label = "Claimed"
            self.claim.disabled = True

    @discord.ui.button(
        label="Ticket Options",
        emoji="🗃️",
        style=discord.ButtonStyle.secondary,
        custom_id="tixora:ticket:options",
    )
    async def options(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        ticket = await interaction.client.service.check_can_manage(
            interaction.channel,
            interaction.user,
            source_message_id=_source_id(interaction),
            action="options",
        )
        await reply(
            interaction,
            embeds.info("🗃️ Ticket Options", "Choose what you want to do with this ticket."),
            view=TicketOptionsView(owner_id=interaction.user.id, ticket_id=ticket.id),
        )

    @discord.ui.button(
        label="Claim",
        emoji="💼",
        style=discord.ButtonStyle.secondary,
        custom_id="tixora:ticket:claim",
    )
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await interaction.client.service.claim_ticket(
            interaction.channel, interaction.user, source_message_id=_source_id(interaction)
        )
        await reply(interaction, embeds.success(result))


class ClosedTicketView(BaseView):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Reopen", emoji="🔓", style=discord.ButtonStyle.success, custom_id="tixora:ticket:reopen"
    )
    async def reopen(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        result = await interaction.client.service.reopen_ticket(
            interaction.channel, interaction.user, source_message_id=_source_id(interaction)
        )
        await reply(interaction, embeds.success(result))

    @discord.ui.button(
        label="Delete", emoji="🗑️", style=discord.ButtonStyle.danger, custom_id="tixora:ticket:delete"
    )
    async def delete(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        ticket = await interaction.client.service.check_can_delete(
            interaction.channel, interaction.user, source_message_id=_source_id(interaction)
        )
        await reply(
            interaction,
            embeds.info(
                "🗑️ Delete this ticket?",
                "A final transcript will be saved, then the channel is permanently removed.",
            ),
            view=ConfirmDeleteView(
                owner_id=interaction.user.id, channel_id=interaction.channel.id, ticket_id=ticket.id
            ),
        )


class ConfirmDeleteView(BaseView):
    """Short-lived, private confirmation. Intentionally not persistent."""

    def __init__(self, *, owner_id: int, channel_id: int, ticket_id: int) -> None:
        super().__init__(timeout=60)
        self.owner_id = owner_id
        self.channel_id = channel_id
        self.ticket_id = ticket_id

    @discord.ui.button(label="Delete permanently", emoji="🗑️", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()  # one use only: a second click can never trigger another delete
        if interaction.channel_id != self.channel_id:
            raise TixoraError("This confirmation is not valid in this channel.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        await interaction.client.service.delete_ticket(
            interaction.channel, interaction.user, expected_ticket_id=self.ticket_id
        )

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(
            embed=embeds.info("Cancelled", "The ticket was not deleted."), view=None
        )