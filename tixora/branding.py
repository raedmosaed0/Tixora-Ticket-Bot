"""Brand identity, ticket categories and shared limits."""

from __future__ import annotations

from dataclasses import dataclass

BRAND_NAME = "Tixora"
FOOTER_TEXT = "Tixora • Support made simple"


class Color:
    PRIMARY = 0x6366F1  # indigo
    SUCCESS = 0x22C55E
    WARNING = 0xF59E0B
    DANGER = 0xEF4444


@dataclass(frozen=True)
class TicketCategory:
    key: str
    label: str
    emoji: str
    description: str


CATEGORIES: dict[str, TicketCategory] = {
    c.key: c
    for c in (
        TicketCategory("general", "General Support", "💬", "Questions and general help"),
        TicketCategory("technical", "Technical Support", "🛠️", "Bugs, errors and technical issues"),
        TicketCategory("billing", "Billing", "💳", "Payments, invoices and subscriptions"),
        TicketCategory("other", "Other", "📩", "Anything that does not fit above"),
    )
}

# Input limits
SUBJECT_MIN, SUBJECT_MAX = 3, 100
DESCRIPTION_MIN, DESCRIPTION_MAX = 10, 1000
REASON_MAX = 500

# Safety limits
MAX_SUPPORT_ROLES = 10
MAX_TICKET_MEMBERS = 20
CHANNELS_PER_CATEGORY = 50  # Discord's hard limit
DELETE_DELAY_SECONDS = 5
