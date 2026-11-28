"""Permission checks and channel permission overwrites."""

from __future__ import annotations

from collections.abc import Iterable

import discord

from .errors import TixoraError

# Everything the bot needs at server level. Discord only lets a bot allow or deny
# a permission in a channel if the bot holds that permission itself.
REQUIRED_BOT_PERMISSIONS = (
    "view_channel",
    "send_messages",
    "embed_links",
    "attach_files",
    "read_message_history",
    "add_reactions",
    "manage_channels",
    "manage_roles",
    "create_public_threads",
    "create_private_threads",
    "send_messages_in_threads",
)


def is_admin(member: discord.Member) -> bool:
    perms = member.guild_permissions
    return perms.administrator or perms.manage_guild


def is_staff(member: discord.Member, support_role_ids: Iterable[int]) -> bool:
    if is_admin(member):
        return True
    allowed = set(support_role_ids)
    return any(role.id in allowed for role in member.roles)


def require_admin(interaction: discord.Interaction) -> discord.Member:
    member = interaction.user
    if interaction.guild is None or not isinstance(member, discord.Member):
        raise TixoraError("This command can only be used inside a server.")
    if not is_admin(member):
        raise TixoraError("You need the **Manage Server** permission to do that.")
    return member


def missing_permissions(permissions: discord.Permissions, required: Iterable[str]) -> list[str]:
    if permissions.administrator:
        return []
    return [name.replace("_", " ").title() for name in required if not getattr(permissions, name)]


def require_bot_permissions(guild: discord.Guild) -> None:
    missing = missing_permissions(guild.me.guild_permissions, REQUIRED_BOT_PERMISSIONS)
    if missing:
        raise TixoraError(f"I am missing these server permissions: **{', '.join(missing)}**.")


def participant_overwrite(*, can_write: bool) -> discord.PermissionOverwrite:
    """Access for the ticket opener and added members."""
    return discord.PermissionOverwrite(
        view_channel=True,
        read_message_history=True,
        send_messages=can_write,
        attach_files=can_write,
        embed_links=can_write,
        add_reactions=can_write,
        create_public_threads=False,
        create_private_threads=False,
        send_messages_in_threads=False,
    )


def staff_overwrite() -> discord.PermissionOverwrite:
    return discord.PermissionOverwrite(
        view_channel=True,
        read_message_history=True,
        send_messages=True,
        attach_files=True,
        embed_links=True,
        add_reactions=True,
    )


def ticket_overwrites(
    guild: discord.Guild, opener: discord.Member, support_roles: Iterable[discord.Role]
) -> dict:
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(
            view_channel=True,
            read_message_history=True,
            send_messages=True,
            attach_files=True,
            embed_links=True,
            manage_channels=True,
        ),
        opener: participant_overwrite(can_write=True),
    }
    for role in support_roles:
        overwrites[role] = staff_overwrite()
    return overwrites
