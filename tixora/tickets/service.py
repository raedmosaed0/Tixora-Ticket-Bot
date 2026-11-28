"""Ticket business logic shared by buttons, modals, slash commands and events."""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import math
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import discord

from .. import embeds
from ..branding import (
    CATEGORIES,
    CHANNELS_PER_CATEGORY,
    DELETE_DELAY_SECONDS,
    DESCRIPTION_MAX,
    DESCRIPTION_MIN,
    MAX_TICKET_MEMBERS,
    REASON_MAX,
    SUBJECT_MAX,
    SUBJECT_MIN,
    Color,
)
from ..database import Database, GuildSettings, Ticket
from ..errors import DuplicateTicketError, TixoraError
from ..permissions import (
    is_admin,
    is_staff,
    participant_overwrite,
    require_bot_permissions,
    staff_overwrite,
    ticket_overwrites,
)
from ..ratelimit import RateLimiter
from ..transcript import TranscriptInfo, generate_transcript
from ..validation import clean_text
from .views import ClosedTicketView, OpenTicketView

log = logging.getLogger("tixora.tickets")


class TicketService:
    def __init__(self, database: Database, transcript_dir: Path) -> None:
        self.db = database
        self.transcript_dir = Path(transcript_dir)
        # One lock per ticket channel so two clicks cannot interleave.
        self._locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.limits = RateLimiter()

    # ======================================================================
    # Helpers
    # ======================================================================

    def throttle(
        self, bucket: str, key: int, *, per: float, limit: int = 1, message: str | None = None
    ) -> None:
        """Raise a friendly error if *key* is acting too fast in *bucket*."""
        wait = self.limits.hit((bucket, key), per=per, limit=limit)
        if wait > 0:
            seconds = math.ceil(wait)
            raise TixoraError(
                message.format(seconds=seconds)
                if message
                else f"You are doing that too fast. Try again in {seconds}s."
            )

    async def require_ticket(self, channel) -> Ticket:
        # Only real guild text channels can be tickets; the lookup is also pinned to the
        # channel's own server so a ticket of another server can never be matched.
        if not isinstance(channel, discord.TextChannel):
            raise TixoraError("This channel is not an active Tixora ticket.")
        ticket = await self.db.get_ticket_by_channel(channel.id, channel.guild.id)
        if ticket is None or ticket.status == "deleted":
            raise TixoraError("This channel is not an active Tixora ticket.")
        if ticket.status == "creating":
            raise TixoraError("This ticket is still being set up. Try again in a few seconds.")
        return ticket

    async def _is_staff(self, member: discord.Member) -> bool:
        settings = await self.db.get_settings(member.guild.id)
        return is_staff(member, settings.support_role_ids)

    @staticmethod
    def _deny(member: discord.abc.User, ticket: Ticket, action: str, message: str):
        """Record a refused attempt (useful to spot abuse) and tell the user why."""
        log.warning(
            "Denied '%s' for user %s on ticket %s (server %s)",
            action,
            member.id,
            ticket.id,
            ticket.guild_id,
        )
        raise TixoraError(message)

    @staticmethod
    def _verify_origin(
        ticket: Ticket, *, source_message_id: int | None, expected_ticket_id: int | None
    ) -> None:
        """Make sure a button or form belongs to this ticket's *current* controls."""
        if expected_ticket_id is not None and ticket.id != expected_ticket_id:
            raise TixoraError("This menu is no longer valid for this ticket.")
        if (
            source_message_id is not None
            and ticket.control_message_id
            and source_message_id != ticket.control_message_id
        ):
            raise TixoraError(
                "Those buttons are outdated. Use the buttons on the latest ticket message "
                "or the slash commands."
            )

    async def _authorize(
        self,
        channel,
        member: discord.Member,
        *,
        staff_only: bool,
        action: str,
        source_message_id: int | None = None,
        expected_ticket_id: int | None = None,
    ) -> Ticket:
        """The single gate every ticket action passes through."""
        if not isinstance(member, discord.Member):
            raise TixoraError("This can only be used inside a server.")
        ticket = await self.require_ticket(channel)
        if member.guild.id != ticket.guild_id:
            self._deny(member, ticket, action, "This channel is not an active Tixora ticket.")
        self._verify_origin(
            ticket, source_message_id=source_message_id, expected_ticket_id=expected_ticket_id
        )
        # Whoever acts must be able to see the channel, whatever the buttons say.
        if not channel.permissions_for(member).view_channel:
            self._deny(member, ticket, action, "You do not have access to this ticket.")
        staff = await self._is_staff(member)
        if staff_only:
            if not staff:
                self._deny(member, ticket, action, "Only support staff can do that.")
        elif member.id != ticket.opener_id and not staff:
            self._deny(
                member, ticket, action, "Only the ticket owner or support staff can do that."
            )
        return ticket

    async def check_can_manage(
        self,
        channel,
        member: discord.Member,
        *,
        source_message_id: int | None = None,
        expected_ticket_id: int | None = None,
        action: str = "manage",
    ) -> Ticket:
        """Close and reopen are allowed for the ticket owner and staff."""
        return await self._authorize(
            channel,
            member,
            staff_only=False,
            action=action,
            source_message_id=source_message_id,
            expected_ticket_id=expected_ticket_id,
        )

    async def _require_staff_ticket(
        self,
        channel,
        member: discord.Member,
        *,
        action: str = "staff action",
        source_message_id: int | None = None,
        expected_ticket_id: int | None = None,
    ) -> Ticket:
        return await self._authorize(
            channel,
            member,
            staff_only=True,
            action=action,
            source_message_id=source_message_id,
            expected_ticket_id=expected_ticket_id,
        )

    async def check_can_delete(
        self,
        channel,
        member: discord.Member,
        *,
        source_message_id: int | None = None,
        expected_ticket_id: int | None = None,
    ) -> Ticket:
        ticket = await self._require_staff_ticket(
            channel,
            member,
            action="delete",
            source_message_id=source_message_id,
            expected_ticket_id=expected_ticket_id,
        )
        if ticket.status != "closed":
            raise TixoraError("Close the ticket before deleting it.")
        return ticket

    @staticmethod
    async def _find_member(guild: discord.Guild, user_id: int) -> discord.Member | None:
        member = guild.get_member(user_id)
        if member is not None:
            return member
        try:
            return await guild.fetch_member(user_id)
        except discord.NotFound:
            return None

    @staticmethod
    async def _channel_exists(guild: discord.Guild, channel_id: int) -> bool:
        """False only when Discord confirms the channel is gone."""
        if guild.get_channel(channel_id) is not None:
            return True
        try:
            await guild.fetch_channel(channel_id)
        except discord.NotFound:
            return False
        except discord.HTTPException:
            return True  # Unsure (e.g. no access): never discard data on a guess.
        return True

    async def send_log(
        self, guild: discord.Guild, embed: discord.Embed, file: discord.File | None = None
    ) -> bool:
        """Post to the log channel. Never raises: logging must not break ticket actions."""
        try:
            settings = await self.db.get_settings(guild.id)
            channel = guild.get_channel(settings.log_channel_id or 0)
            if channel is None:
                log.warning("No usable log channel in server %s", guild.id)
                return False
            kwargs = {"embed": embed}
            if file is not None:
                kwargs["file"] = file
            await channel.send(**kwargs)
            return True
        except discord.HTTPException as exc:
            log.warning("Could not write to the log channel in server %s: %s", guild.id, exc)
            return False

    async def _retire_controls(self, channel, message_id: int | None) -> None:
        """Remove buttons from an outdated control message."""
        if not message_id:
            return
        try:
            await channel.get_partial_message(message_id).edit(view=None)
        except discord.HTTPException:
            pass  # The message was deleted; nothing to retire.

    async def _post_controls(
        self, channel, ticket: Ticket, *, embed_list: list, view: discord.ui.View, **kwargs
    ) -> None:
        message = await channel.send(embeds=embed_list, view=view, **kwargs)
        await self.db.set_control_message(ticket.id, message.id)
        await self._retire_controls(channel, ticket.control_message_id)

    async def _set_participant_access(
        self, channel, ticket: Ticket, actor: discord.Member, *, can_write: bool
    ) -> None:
        settings = await self.db.get_settings(channel.guild.id)
        user_ids = [ticket.opener_id, *await self.db.list_members(ticket.id)]
        for user_id in user_ids:
            member = await self._find_member(channel.guild, user_id)
            if member is None:
                continue  # Left the server.
            # Staff who happen to be participants are never locked out.
            writable = can_write or is_staff(member, settings.support_role_ids)
            await channel.set_permissions(
                member,
                overwrite=participant_overwrite(can_write=writable),
                reason=f"Tixora: updated by {actor} ({actor.id})",
            )

    async def _welcome_embeds(
        self, guild: discord.Guild, ticket: Ticket, opener: discord.Member | None = None
    ) -> list[discord.Embed]:
        """The embeds shown at the top of an open ticket."""
        settings = await self.db.get_settings(guild.id)
        roles = [r for r in (guild.get_role(i) for i in settings.support_role_ids) if r]
        if opener is None:
            try:
                opener = await self._find_member(guild, ticket.opener_id)
            except discord.HTTPException:
                opener = None  # The avatar is optional; never fail because of it.
        result = [embeds.ticket_welcome(ticket, opener, roles)]
        if ticket.description:  # Tickets opened before the form was removed.
            result.append(embeds.ticket_description(ticket))
        return result

    # ======================================================================
    # Opening
    # ======================================================================

    async def _require_ready(self, guild: discord.Guild) -> tuple[GuildSettings, object, list]:
        settings = await self.db.get_settings(guild.id)
        category = guild.get_channel(settings.ticket_category_id or 0)
        roles = [r for r in (guild.get_role(i) for i in settings.support_role_ids) if r]
        if (
            not isinstance(category, discord.CategoryChannel)
            or guild.get_channel(settings.log_channel_id or 0) is None
            or not roles
        ):
            raise TixoraError(
                "The ticket system is not fully set up. Please ask an administrator "
                "to run `/ticket setup`."
            )
        require_bot_permissions(guild)
        if len(category.channels) >= CHANNELS_PER_CATEGORY:
            raise TixoraError("The ticket category is full. Please let a staff member know.")
        return settings, category, roles

    async def ensure_can_open(self, member: discord.Member) -> None:
        await self._require_ready(member.guild)
        existing = await self.db.get_active_ticket(member.guild.id, member.id)
        if existing is None:
            return
        if existing.status == "open" and not await self._channel_exists(
            member.guild, existing.channel_id
        ):
            await self.db.mark_deleted(existing.id)
            return
        where = f": <#{existing.channel_id}>" if existing.channel_id else " being created"
        raise DuplicateTicketError(f"You already have an open ticket{where}.")

    async def create_ticket(
        self, member: discord.Member, category_key: str, subject: str = "", description: str = ""
    ):
        if category_key not in CATEGORIES:
            raise TixoraError("Unknown ticket category.")
        # Tickets open straight from the panel buttons, so there is no form to validate.
        has_subject = bool(subject)
        if has_subject:
            subject = clean_text(
                subject,
                field="Subject",
                min_length=SUBJECT_MIN,
                max_length=SUBJECT_MAX,
                single_line=True,
            )
        subject = subject or CATEGORIES[category_key].label
        if description:
            description = clean_text(
                description,
                field="Description",
                min_length=DESCRIPTION_MIN,
                max_length=DESCRIPTION_MAX,
            )
        guild = member.guild
        await self.ensure_can_open(member)
        _, category, roles = await self._require_ready(guild)

        # Stop one user (or a raid) from flooding the server with ticket channels.
        self.throttle("open", member.id, per=20)
        self.throttle(
            "open-guild",
            guild.id,
            per=30,
            limit=10,
            message="Many tickets are being opened right now. Please try again in {seconds}s.",
        )

        # Raises DuplicateTicketError if a second request slipped in concurrently.
        try:
            ticket = await self.db.reserve_ticket(
                guild.id, member.id, category_key, subject, description
            )
        except DuplicateTicketError:
            raise DuplicateTicketError("You already have an open ticket.") from None

        channel = None
        try:
            channel = await guild.create_text_channel(
                name=f"ticket-{ticket.number:04d}",
                category=category,
                overwrites=ticket_overwrites(guild, member, roles),
                topic=f"Tixora ticket #{ticket.number:04d} | Owner ID: {member.id}",
                reason=f"Tixora ticket opened by {member} ({member.id})",
            )
            await self.db.attach_channel(ticket.id, channel.id)
            ticket = await self.db.get_ticket(ticket.id)
            mentions = " | ".join([member.mention, *(r.mention for r in roles)])
            await self._post_controls(
                channel,
                ticket,
                embed_list=await self._welcome_embeds(guild, ticket, member),
                view=OpenTicketView(),
                content=mentions,
                allowed_mentions=discord.AllowedMentions(everyone=False, users=[member], roles=roles),
            )
            await self.db.activate_ticket(ticket.id)
        except BaseException:
            # Roll back so a failed attempt never blocks the user.
            if channel is not None:
                try:
                    await channel.delete(reason="Tixora: ticket creation failed")
                except discord.HTTPException:
                    log.warning("Could not remove unfinished ticket channel %s", channel.id)
            await self.db.delete_reservation(ticket.id)
            raise

        ticket = await self.db.get_ticket(ticket.id)
        await self.send_log(
            guild,
            embeds.log_entry(
                "🎫 Ticket Opened",
                ticket,
                member.id,
                Color.SUCCESS,
                [("Subject", embeds.safe_markdown(ticket.subject))] if has_subject else [],
            ),
        )
        return channel

    # ======================================================================
    # Claim, close, reopen, delete
    # ======================================================================

    async def claim_ticket(
        self, channel, member: discord.Member, *, source_message_id: int | None = None
    ) -> str:
        async with self._locks[channel.id]:
            ticket = await self._require_staff_ticket(
                channel, member, action="claim", source_message_id=source_message_id
            )
            if ticket.status != "open":
                raise TixoraError("Only open tickets can be claimed.")
            if ticket.opener_id == member.id:
                raise TixoraError("You cannot claim your own ticket.")
            if ticket.claimed_by == member.id:
                raise TixoraError("You have already claimed this ticket.")
            # Administrators may take over; so may staff if the claimer has left.
            force = False
            if ticket.claimed_by:
                claimer = await self._find_member(channel.guild, ticket.claimed_by)
                force = (
                    is_admin(member)
                    or claimer is None
                    or not await self._is_staff(claimer)
                )
            if not await self.db.claim_ticket(ticket.id, member.id, force=force):
                raise TixoraError(f"This ticket is already claimed by <@{ticket.claimed_by}>.")
            ticket = await self.db.get_ticket(ticket.id)

            if ticket.control_message_id:
                try:
                    await channel.get_partial_message(ticket.control_message_id).edit(
                        embeds=await self._welcome_embeds(channel.guild, ticket),
                        view=OpenTicketView(claimed=True),
                    )
                except discord.HTTPException as exc:
                    log.warning("Could not update control message: %s", exc)
            try:
                await channel.send(
                    embed=embeds.info("🙋 Ticket Claimed", f"{member.mention} will assist you.")
                )
            except discord.HTTPException as exc:
                log.warning("Could not announce claim: %s", exc)

        await self.send_log(channel.guild, embeds.log_entry("🙋 Ticket Claimed", ticket, member.id))
        return "You have claimed this ticket."

    async def close_ticket(
        self,
        channel,
        member: discord.Member,
        reason: str = "",
        *,
        expected_ticket_id: int | None = None,
    ) -> str:
        reason = clean_text(reason, field="Reason", max_length=REASON_MAX)
        async with self._locks[channel.id]:
            ticket = await self.check_can_manage(
                channel, member, action="close", expected_ticket_id=expected_ticket_id
            )
            if ticket.status != "open":
                raise TixoraError("This ticket is already closed.")
            # After authorisation, so strangers can never put a ticket on cooldown.
            self.throttle(
                "ticket-state",
                channel.id,
                per=10,
                message="This ticket was just changed. Try again in {seconds}s.",
            )
            if not await self.db.close_ticket(ticket.id, member.id, reason):
                raise TixoraError("This ticket is already closed.")
            try:
                await self._set_participant_access(channel, ticket, member, can_write=False)
            except BaseException:
                try:
                    await self.db.reopen_ticket(ticket.id)
                except DuplicateTicketError:
                    pass  # The owner opened another ticket meanwhile; stay closed.
                raise
            ticket = await self.db.get_ticket(ticket.id)
            try:
                await self._post_controls(
                    channel, ticket, embed_list=[embeds.ticket_closed(ticket)], view=ClosedTicketView()
                )
            except discord.HTTPException as exc:
                log.warning("Could not post closed controls in %s: %s", channel.id, exc)

            extra = [("Reason", embeds.safe_markdown(reason) if reason else "No reason provided")]
            saved, logged = await self._archive(
                channel, ticket, member, "🔒 Ticket Closed", Color.WARNING, extra
            )

        if saved and logged:
            return "Ticket closed. The transcript was sent to the log channel."
        if saved:
            return (
                "Ticket closed. The transcript was saved on the bot host, but it could not be "
                "attached in the log channel. Ask an administrator to check `/ticket-settings view`."
            )
        return (
            "Ticket closed, but the transcript could not be generated. "
            "It will be attempted again before the channel is deleted."
        )

    async def _archive(
        self,
        channel,
        ticket: Ticket,
        actor: discord.Member,
        title: str,
        color: int,
        extra: list[tuple[str, str]],
    ) -> tuple[bool, bool]:
        """Create a transcript, keep a local copy and post it to the log channel.

        Returns (saved_locally, attached_in_log_channel).
        """
        guild = channel.guild

        def person(user_id: int | None) -> str:
            if not user_id:
                return "—"
            found = guild.get_member(user_id)
            return f"{found.display_name} ({user_id})" if found else str(user_id)

        info = TranscriptInfo(
            guild_name=guild.name,
            channel_name=channel.name,
            details=[
                ("Ticket", f"#{ticket.number:04d}"),
                ("Category", CATEGORIES[ticket.category].label),
                ("Subject", ticket.subject),
                ("Opened by", person(ticket.opener_id)),
                ("Claimed by", person(ticket.claimed_by)),
                ("Closed by", person(ticket.closed_by)),
                ("Close reason", ticket.close_reason or "—"),
                ("Created", ticket.created_at),
                ("Closed", ticket.closed_at or "—"),
            ],
        )
        filename = (
            f"tixora-{guild.id}-ticket-{ticket.number:04d}-"
            f"{datetime.now():%Y%m%d-%H%M%S}.html"
        )
        try:
            data = await generate_transcript(channel, info)
            path = (self.transcript_dir / filename).resolve()
            if path.parent != self.transcript_dir.resolve():
                raise ValueError("Transcript path escaped the transcript folder")

            def write() -> None:
                # Private folder and file, written atomically so a crash never leaves
                # a half-written transcript behind.
                self.transcript_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
                tmp = path.with_suffix(".tmp")
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                os.replace(tmp, path)

            await asyncio.to_thread(write)
        except Exception:
            log.exception("Transcript failed for ticket %s", ticket.id)
            await self.send_log(
                guild,
                embeds.log_entry(
                    title, ticket, actor.id, color, [*extra, ("Transcript", "⚠️ Generation failed")]
                ),
            )
            return False, False

        # The hash lets anyone later prove the saved file was not edited.
        digest = hashlib.sha256(data).hexdigest()
        entry = embeds.log_entry(
            title, ticket, actor.id, color, [*extra, ("Transcript SHA-256", f"`{digest}`")]
        )

        # Never post a full transcript into a log channel that everyone can read.
        settings = await self.db.get_settings(guild.id)
        log_channel = guild.get_channel(settings.log_channel_id or 0)
        log_is_private = log_channel is not None and not log_channel.permissions_for(
            guild.default_role
        ).view_channel

        if log_is_private and len(data) <= guild.filesize_limit:
            file = discord.File(io.BytesIO(data), filename=filename)
            if await self.send_log(guild, entry, file):
                return True, True
        reason = (
            "the log channel is visible to everyone" if not log_is_private else "upload failed"
        )
        entry.add_field(
            name="Transcript",
            value=f"Not attached ({reason}). Saved on the bot host as `{filename}`",
            inline=False,
        )
        await self.send_log(guild, entry)
        return True, False

    async def reopen_ticket(
        self, channel, member: discord.Member, *, source_message_id: int | None = None
    ) -> str:
        async with self._locks[channel.id]:
            ticket = await self.check_can_manage(
                channel, member, action="reopen", source_message_id=source_message_id
            )
            if ticket.status != "closed":
                raise TixoraError("This ticket is already open.")
            # A ticket that staff closed must not be reopened by its owner.
            if (
                member.id == ticket.opener_id
                and ticket.closed_by not in (None, ticket.opener_id)
                and not await self._is_staff(member)
            ):
                self._deny(
                    member,
                    ticket,
                    "reopen",
                    "Support staff closed this ticket, so only staff can reopen it.",
                )
            self.throttle(
                "ticket-state",
                channel.id,
                per=10,
                message="This ticket was just changed. Try again in {seconds}s.",
            )
            if await self._find_member(channel.guild, ticket.opener_id) is None:
                raise TixoraError("The ticket owner has left the server.")
            try:
                changed = await self.db.reopen_ticket(ticket.id)
            except DuplicateTicketError:
                raise DuplicateTicketError(
                    "The ticket owner already has another open ticket. Close that one first."
                ) from None
            if not changed:
                raise TixoraError("This ticket can no longer be reopened.")
            try:
                await self._set_participant_access(channel, ticket, member, can_write=True)
            except BaseException:
                await self.db.close_ticket(ticket.id, ticket.closed_by, ticket.close_reason or "")
                raise
            ticket = await self.db.get_ticket(ticket.id)
            await self._post_controls(
                channel,
                ticket,
                embed_list=await self._welcome_embeds(channel.guild, ticket),
                view=OpenTicketView(claimed=ticket.claimed_by is not None),
                content=f"<@{ticket.opener_id}> your ticket has been reopened.",
                allowed_mentions=discord.AllowedMentions(
                    everyone=False, roles=False, users=[discord.Object(ticket.opener_id)]
                ),
            )
        await self.send_log(
            channel.guild, embeds.log_entry("🔓 Ticket Reopened", ticket, member.id, Color.SUCCESS)
        )
        return "Ticket reopened."

    async def delete_ticket(
        self, channel, member: discord.Member, *, expected_ticket_id: int | None = None
    ) -> None:
        async with self._locks[channel.id]:
            ticket = await self.check_can_delete(
                channel, member, expected_ticket_id=expected_ticket_id
            )
            saved, _ = await self._archive(
                channel, ticket, member, "🗑️ Ticket Deletion", Color.DANGER, []
            )
            if not saved:
                raise TixoraError("The transcript could not be saved, so the channel was not deleted.")
            try:
                await channel.send(
                    embed=embeds.base(
                        "🗑️ Deleting Ticket",
                        f"This channel will be removed in {DELETE_DELAY_SECONDS} seconds.",
                        Color.DANGER,
                    )
                )
            except discord.HTTPException:
                pass
            await asyncio.sleep(DELETE_DELAY_SECONDS)
            # Mark first so the channel-delete event does not report it a second time.
            await self.db.mark_deleted(ticket.id)
            try:
                await channel.delete(reason=f"Tixora: deleted by {member} ({member.id})")
            except discord.NotFound:
                pass
            except BaseException:
                await self.db.restore_closed(ticket.id)
                raise
        self._locks.pop(channel.id, None)

    # ======================================================================
    # Members
    # ======================================================================

    async def add_member(self, channel, actor: discord.Member, target: discord.Member) -> str:
        async with self._locks[channel.id]:
            ticket = await self._require_staff_ticket(channel, actor, action="add member")
            if ticket.status != "open":
                raise TixoraError("Reopen the ticket before adding members.")
            if target.bot:
                raise TixoraError("Bots cannot be added to tickets.")
            if target.id == ticket.opener_id or await self._is_staff(target):
                raise TixoraError(f"{target.mention} already has access to this ticket.")
            members = await self.db.list_members(ticket.id)
            if target.id not in members and len(members) >= MAX_TICKET_MEMBERS:
                raise TixoraError(f"A ticket can have at most {MAX_TICKET_MEMBERS} added members.")
            if not await self.db.add_member(ticket.id, target.id):
                raise TixoraError(f"{target.mention} has already been added.")
            try:
                await channel.set_permissions(
                    target,
                    overwrite=participant_overwrite(can_write=True),
                    reason=f"Tixora: added by {actor} ({actor.id})",
                )
            except BaseException:
                await self.db.remove_member(ticket.id, target.id)
                raise
            try:
                await channel.send(
                    embed=embeds.info("➕ Member Added", f"{target.mention} joined this ticket.")
                )
            except discord.HTTPException as exc:
                log.warning("Could not announce new member: %s", exc)
        await self.send_log(
            channel.guild,
            embeds.log_entry("➕ Member Added", ticket, actor.id, extra=[("Member", target.mention)]),
        )
        return f"Added {target.mention} to the ticket."

    async def remove_member(self, channel, actor: discord.Member, target: discord.abc.User) -> str:
        async with self._locks[channel.id]:
            ticket = await self._require_staff_ticket(channel, actor, action="remove member")
            if target.id == ticket.opener_id:
                raise TixoraError("The ticket owner cannot be removed.")
            if target.id not in await self.db.list_members(ticket.id):
                raise TixoraError(
                    "Only members added with `/ticket add` can be removed. "
                    "Staff access is controlled by support roles."
                )
            member = await self._find_member(channel.guild, target.id)
            if member is None:
                # Keep the record so access can still be revoked if they come back.
                raise TixoraError(
                    f"{target.mention} is not in the server right now and cannot see this ticket. "
                    "Remove them if they rejoin."
                )
            await channel.set_permissions(
                member, overwrite=None, reason=f"Tixora: removed by {actor} ({actor.id})"
            )
            await self.db.remove_member(ticket.id, target.id)
            try:
                await channel.send(
                    embed=embeds.info("➖ Member Removed", f"{target.mention} left this ticket.")
                )
            except discord.HTTPException as exc:
                log.warning("Could not announce removal: %s", exc)
        await self.send_log(
            channel.guild,
            embeds.log_entry("➖ Member Removed", ticket, actor.id, extra=[("Member", target.mention)]),
        )
        return f"Removed {target.mention} from the ticket."

    # ======================================================================
    # Maintenance
    # ======================================================================

    async def sync_support_role(
        self, guild: discord.Guild, role: discord.Role, *, grant: bool
    ) -> int:
        """Apply a support-role change to existing tickets. Returns the number of failures."""
        failures = 0
        for ticket in await self.db.list_live_tickets(guild.id):
            channel = guild.get_channel(ticket.channel_id or 0)
            if channel is None:
                continue
            try:
                await channel.set_permissions(
                    role,
                    overwrite=staff_overwrite() if grant else None,
                    reason="Tixora: support roles changed",
                )
            except discord.HTTPException:
                failures += 1
        return failures

    async def handle_channel_deleted(self, guild: discord.Guild, channel_id: int) -> None:
        ticket = await self.db.get_ticket_by_channel(channel_id, guild.id)
        if ticket is None or ticket.status == "creating":
            return
        if await self.db.mark_deleted(ticket.id):
            await self.send_log(
                guild,
                embeds.log_entry(
                    "🗑️ Ticket Channel Removed",
                    ticket,
                    None,
                    Color.DANGER,
                    [("Note", "The channel was deleted outside Tixora.")],
                ),
            )
        self._locks.pop(channel_id, None)

    async def reconcile(self, bot: discord.Client, started_at: str) -> None:
        """Repair state after downtime or an unexpected shutdown."""
        for ticket in await self.db.list_live_tickets():
            # Tickets created by this process are being handled normally.
            if ticket.status == "creating" and ticket.created_at >= started_at:
                continue
            guild = bot.get_guild(ticket.guild_id)
            if guild is None or guild.unavailable:
                continue
            try:
                exists = ticket.channel_id is not None and await self._channel_exists(
                    guild, ticket.channel_id
                )
                if ticket.status == "creating":
                    if not exists:
                        await self.db.delete_reservation(ticket.id)
                        continue
                    channel = guild.get_channel(ticket.channel_id)
                    if channel is None:
                        continue
                    await self._post_controls(
                        channel,
                        ticket,
                        embed_list=await self._welcome_embeds(guild, ticket),
                        view=OpenTicketView(),
                    )
                    await self.db.activate_ticket(ticket.id)
                elif not exists:
                    await self.handle_channel_deleted(guild, ticket.channel_id or 0)
                    await self.db.mark_deleted(ticket.id)
            except discord.HTTPException as exc:
                log.warning("Could not reconcile ticket %s: %s", ticket.id, exc)