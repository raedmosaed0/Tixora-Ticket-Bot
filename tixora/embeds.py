"""All Tixora embeds, so the look stays consistent."""

from __future__ import annotations

from datetime import datetime

import discord

from .branding import CATEGORIES, FOOTER_TEXT, Color
from .database import Ticket


def base(title: str, description: str = "", color: int = Color.PRIMARY) -> discord.Embed:
    embed = discord.Embed(
        title=title, description=description, color=color, timestamp=discord.utils.utcnow()
    )
    embed.set_footer(text=FOOTER_TEXT)
    return embed


def success(description: str) -> discord.Embed:
    return base("✅ Success", description, Color.SUCCESS)


def error(description: str) -> discord.Embed:
    return base("⚠️ Something needs attention", description, Color.DANGER)


def info(title: str, description: str) -> discord.Embed:
    return base(title, description)


def safe_markdown(text: str) -> str:
    """Neutralise formatting and masked links in user supplied text."""
    return discord.utils.escape_markdown(text).replace("](", "]\u200b(")


def category_label(key: str) -> str:
    category = CATEGORIES.get(key)
    return f"{category.emoji} {category.label}" if category else key


def timestamp(iso: str, style: str = "f") -> str:
    return discord.utils.format_dt(datetime.fromisoformat(iso), style)


# Same colour as Discord's dark embed background, so the side stripe is invisible.
TICKET_COLOR = 0x2B2D31

# Code block languages only control the text colour of the two boxed values.
NUMBER_LANG = "py"   # orange
SECTION_LANG = "css"  # blue-ish


def category_name(key: str) -> str:
    category = CATEGORIES.get(key)
    return category.label if category else key


def ticket_welcome(
    ticket: Ticket,
    opener: discord.abc.User | None = None,
    roles: list[discord.Role] | None = None,
) -> discord.Embed:
    """The main message inside a ticket: owner, admins, date, number and section."""
    embed = discord.Embed(color=TICKET_COLOR)
    admins = " ".join(role.mention for role in roles or []) or "—"

    embed.add_field(name="[👤] : Ticket Owner", value=f"<@{ticket.opener_id}>")
    embed.add_field(name="[🛡️] : Ticket Admins", value=admins[:1024])
    embed.add_field(name="[📅] : Ticket Date", value=timestamp(ticket.created_at, "F"), inline=False)
    embed.add_field(
        name="[🔢] : Ticket Number", value=f"```{NUMBER_LANG}\n{ticket.number}\n```"
    )
    embed.add_field(
        name="[❔] : Ticket Section",
        value=f"```{SECTION_LANG}\n{category_name(ticket.category)}\n```",
    )
    if opener is not None:
        embed.set_thumbnail(url=opener.display_avatar.url)
    return embed


def ticket_description(ticket: Ticket) -> discord.Embed:
    """What the member typed in the form, in the same style as the main embed."""
    text = (
        f"**[📌] : Ticket Subject**\n{safe_markdown(ticket.subject)}\n\n"
        f"**[📝] : Ticket Description**\n{safe_markdown(ticket.description)}"
    )
    return discord.Embed(description=text[:4096], color=TICKET_COLOR)


def ticket_closed(ticket: Ticket) -> discord.Embed:
    embed = base(
        "🔒 Ticket Closed",
        "This ticket is now read-only for members. It can be reopened, "
        "or deleted by staff.",
        Color.WARNING,
    )
    if ticket.closed_by:
        embed.add_field(name="Closed by", value=f"<@{ticket.closed_by}>")
    reason = safe_markdown(ticket.close_reason) if ticket.close_reason else "No reason provided"
    embed.add_field(name="Reason", value=reason[:1024], inline=False)
    return embed


def log_entry(
    title: str,
    ticket: Ticket,
    actor_id: int | None,
    color: int = Color.PRIMARY,
    extra: list[tuple[str, str]] | None = None,
) -> discord.Embed:
    embed = base(title, color=color)
    embed.add_field(name="Ticket", value=f"#{ticket.number:04d}")
    embed.add_field(name="Category", value=category_label(ticket.category))
    embed.add_field(name="Opened by", value=f"<@{ticket.opener_id}>")
    if actor_id:
        embed.add_field(name="Action by", value=f"<@{actor_id}>")
    if ticket.channel_id:
        embed.add_field(name="Channel", value=f"<#{ticket.channel_id}>")
    embed.add_field(name="Created", value=timestamp(ticket.created_at))
    for name, value in extra or []:
        embed.add_field(name=name, value=value[:1024], inline=False)
    return embed