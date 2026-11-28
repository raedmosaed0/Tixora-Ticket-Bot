"""SQLite persistence.

Uses the standard library driver. Every query runs in a worker thread so the
Discord event loop is never blocked, and a lock serialises access to the single
connection.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

from .errors import DuplicateTicketError

T = TypeVar("T")

log = logging.getLogger("tixora.database")

# Columns that _set_setting may write. The name is interpolated into SQL, so it is
# checked against this list instead of being trusted.
SETTING_COLUMNS = frozenset({"ticket_category_id", "log_channel_id"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id            INTEGER PRIMARY KEY,
    ticket_category_id  INTEGER,
    log_channel_id      INTEGER,
    last_ticket_number  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS support_roles (
    guild_id  INTEGER NOT NULL,
    role_id   INTEGER NOT NULL,
    PRIMARY KEY (guild_id, role_id)
);

CREATE TABLE IF NOT EXISTS tickets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id            INTEGER NOT NULL,
    number              INTEGER NOT NULL,
    channel_id          INTEGER UNIQUE,
    opener_id           INTEGER NOT NULL,
    category            TEXT    NOT NULL,
    subject             TEXT    NOT NULL,
    description         TEXT    NOT NULL,
    status              TEXT    NOT NULL
                        CHECK (status IN ('creating', 'open', 'closed', 'deleted')),
    claimed_by          INTEGER,
    control_message_id  INTEGER,
    created_at          TEXT    NOT NULL,
    closed_at           TEXT,
    closed_by           INTEGER,
    close_reason        TEXT,
    UNIQUE (guild_id, number)
);

-- The database itself guarantees one open ticket per user per server.
CREATE UNIQUE INDEX IF NOT EXISTS one_active_ticket_per_user
    ON tickets (guild_id, opener_id) WHERE status IN ('creating', 'open');

-- Defence in depth: even a bug (or a manual edit) cannot rewrite who owns a ticket,
-- which server it belongs to, or jump it through an impossible status change.
CREATE TRIGGER IF NOT EXISTS tickets_identity_is_read_only
BEFORE UPDATE OF id, guild_id, number, opener_id, category, created_at ON tickets
BEGIN
    SELECT RAISE(ABORT, 'ticket identity columns are read-only');
END;

CREATE TRIGGER IF NOT EXISTS tickets_status_flow
BEFORE UPDATE OF status ON tickets
WHEN NOT (
    OLD.status = NEW.status
    OR (OLD.status = 'creating' AND NEW.status IN ('open', 'deleted'))
    OR (OLD.status = 'open'     AND NEW.status IN ('closed', 'deleted'))
    OR (OLD.status = 'closed'   AND NEW.status IN ('open', 'deleted'))
    OR (OLD.status = 'deleted'  AND NEW.status = 'closed')
)
BEGIN
    SELECT RAISE(ABORT, 'invalid ticket status change');
END;

-- Only unfinished reservations may be removed; real tickets are kept for the audit trail.
CREATE TRIGGER IF NOT EXISTS tickets_keep_history
BEFORE DELETE ON tickets
WHEN OLD.status <> 'creating'
BEGIN
    SELECT RAISE(ABORT, 'only unfinished ticket reservations can be deleted');
END;

CREATE TABLE IF NOT EXISTS ticket_members (
    ticket_id  INTEGER NOT NULL REFERENCES tickets (id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL,
    PRIMARY KEY (ticket_id, user_id)
);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class GuildSettings:
    guild_id: int
    ticket_category_id: int | None = None
    log_channel_id: int | None = None
    support_role_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class Ticket:
    id: int
    guild_id: int
    number: int
    channel_id: int | None
    opener_id: int
    category: str
    subject: str
    description: str
    status: str
    claimed_by: int | None
    control_message_id: int | None
    created_at: str
    closed_at: str | None
    closed_by: int | None
    close_reason: str | None


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    # ----- lifecycle ---------------------------------------------------------

    async def connect(self) -> None:
        def _open() -> None:
            # Private folder and file: the database holds every ticket's contents.
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            # Create the file ourselves with 0600 so SQLite's -wal/-shm files inherit it.
            os.close(os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600))

            conn = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA trusted_schema = OFF")  # ignore SQL functions hidden in the schema
            conn.execute("PRAGMA secure_delete = ON")  # overwrite deleted data
            conn.execute("PRAGMA cell_size_check = ON")  # detect corruption early
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = FULL")
            if hasattr(conn, "setconfig"):  # Python 3.12+
                conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
            if hasattr(conn, "setlimit"):  # Python 3.11+
                conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 64 * 1024)

            # Refuse to run on a damaged file rather than silently serving wrong data.
            result = conn.execute("PRAGMA quick_check").fetchone()[0]
            if result != "ok":
                conn.close()
                raise RuntimeError(f"SQLite integrity check failed for {self.path}: {result}")

            conn.executescript(SCHEMA)
            conn.commit()
            self._conn = conn
            self._restrict_files()

        await asyncio.to_thread(_open)

    def _restrict_files(self) -> None:
        """Make the database and its WAL files readable by the bot's user only."""
        for suffix in ("", "-wal", "-shm"):
            target = Path(f"{self.path}{suffix}")
            try:
                if target.exists():
                    os.chmod(target, 0o600)
            except OSError as exc:  # e.g. Windows or a read-only mount
                log.warning("Could not restrict permissions on %s: %s", target, exc)

    async def close(self) -> None:
        def _close() -> None:
            with self._lock:
                if self._conn is not None:
                    self._conn.close()
                    self._conn = None

        await asyncio.to_thread(_close)

    async def _run(self, operation: Callable[[sqlite3.Connection], T]) -> T:
        """Run *operation* in a thread inside a transaction (commit or rollback)."""

        def _locked() -> T:
            with self._lock:
                if self._conn is None:
                    raise RuntimeError("Database is not connected.")
                with self._conn:
                    return operation(self._conn)

        return await asyncio.to_thread(_locked)

    # ----- settings ----------------------------------------------------------

    async def get_settings(self, guild_id: int) -> GuildSettings:
        def op(conn: sqlite3.Connection) -> GuildSettings:
            row = conn.execute(
                "SELECT ticket_category_id, log_channel_id FROM guild_settings WHERE guild_id = ?",
                (guild_id,),
            ).fetchone()
            roles = conn.execute(
                "SELECT role_id FROM support_roles WHERE guild_id = ? ORDER BY role_id",
                (guild_id,),
            ).fetchall()
            return GuildSettings(
                guild_id=guild_id,
                ticket_category_id=row["ticket_category_id"] if row else None,
                log_channel_id=row["log_channel_id"] if row else None,
                support_role_ids=tuple(r["role_id"] for r in roles),
            )

        return await self._run(op)

    async def _set_setting(self, guild_id: int, column: str, value: int | None) -> None:
        if column not in SETTING_COLUMNS:
            raise ValueError(f"Unknown setting column: {column!r}")

        def op(conn: sqlite3.Connection) -> None:
            conn.execute("INSERT OR IGNORE INTO guild_settings (guild_id) VALUES (?)", (guild_id,))
            conn.execute(f"UPDATE guild_settings SET {column} = ? WHERE guild_id = ?", (value, guild_id))

        await self._run(op)

    async def set_log_channel(self, guild_id: int, channel_id: int | None) -> None:
        await self._set_setting(guild_id, "log_channel_id", channel_id)

    async def set_ticket_category(self, guild_id: int, category_id: int | None) -> None:
        await self._set_setting(guild_id, "ticket_category_id", category_id)

    async def add_support_role(self, guild_id: int, role_id: int) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "INSERT OR IGNORE INTO support_roles (guild_id, role_id) VALUES (?, ?)",
                (guild_id, role_id),
            )
            return cur.rowcount > 0

        return await self._run(op)

    async def remove_support_role(self, guild_id: int, role_id: int) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "DELETE FROM support_roles WHERE guild_id = ? AND role_id = ?", (guild_id, role_id)
            )
            return cur.rowcount > 0

        return await self._run(op)

    # ----- tickets -----------------------------------------------------------

    @staticmethod
    def _ticket(row: sqlite3.Row | None) -> Ticket | None:
        return Ticket(**dict(row)) if row else None

    async def reserve_ticket(
        self, guild_id: int, opener_id: int, category: str, subject: str, description: str
    ) -> Ticket:
        """Atomically allocate a ticket number in the 'creating' state."""

        def op(conn: sqlite3.Connection) -> Ticket:
            conn.execute("INSERT OR IGNORE INTO guild_settings (guild_id) VALUES (?)", (guild_id,))
            conn.execute(
                "UPDATE guild_settings SET last_ticket_number = last_ticket_number + 1 "
                "WHERE guild_id = ?",
                (guild_id,),
            )
            number = conn.execute(
                "SELECT last_ticket_number FROM guild_settings WHERE guild_id = ?", (guild_id,)
            ).fetchone()[0]
            cur = conn.execute(
                "INSERT INTO tickets (guild_id, number, opener_id, category, subject, "
                "description, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'creating', ?)",
                (guild_id, number, opener_id, category, subject, description, utcnow()),
            )
            row = conn.execute("SELECT * FROM tickets WHERE id = ?", (cur.lastrowid,)).fetchone()
            return Ticket(**dict(row))

        try:
            return await self._run(op)
        except sqlite3.IntegrityError as exc:
            raise DuplicateTicketError() from exc

    async def delete_reservation(self, ticket_id: int) -> None:
        await self._run(
            lambda c: c.execute("DELETE FROM tickets WHERE id = ? AND status = 'creating'", (ticket_id,))
        )

    async def attach_channel(self, ticket_id: int, channel_id: int) -> None:
        await self._run(
            lambda c: c.execute("UPDATE tickets SET channel_id = ? WHERE id = ?", (channel_id, ticket_id))
        )

    async def activate_ticket(self, ticket_id: int) -> None:
        await self._run(
            lambda c: c.execute(
                "UPDATE tickets SET status = 'open' WHERE id = ? AND status = 'creating'", (ticket_id,)
            )
        )

    async def set_control_message(self, ticket_id: int, message_id: int | None) -> None:
        await self._run(
            lambda c: c.execute(
                "UPDATE tickets SET control_message_id = ? WHERE id = ?", (message_id, ticket_id)
            )
        )

    async def get_ticket(self, ticket_id: int) -> Ticket | None:
        return await self._run(
            lambda c: self._ticket(c.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone())
        )

    async def get_ticket_by_channel(
        self, channel_id: int, guild_id: int | None = None
    ) -> Ticket | None:
        """Look a ticket up by its channel. When *guild_id* is given, tickets of other
        servers are never returned."""
        return await self._run(
            lambda c: self._ticket(
                c.execute(
                    "SELECT * FROM tickets WHERE channel_id = ? AND (? IS NULL OR guild_id = ?)",
                    (channel_id, guild_id, guild_id),
                ).fetchone()
            )
        )

    async def get_active_ticket(self, guild_id: int, opener_id: int) -> Ticket | None:
        return await self._run(
            lambda c: self._ticket(
                c.execute(
                    "SELECT * FROM tickets WHERE guild_id = ? AND opener_id = ? "
                    "AND status IN ('creating', 'open')",
                    (guild_id, opener_id),
                ).fetchone()
            )
        )

    async def list_live_tickets(self, guild_id: int | None = None) -> list[Ticket]:
        """All tickets that are not deleted, optionally limited to one server."""

        def op(conn: sqlite3.Connection) -> list[Ticket]:
            rows = conn.execute(
                "SELECT * FROM tickets WHERE status != 'deleted' "
                "AND (? IS NULL OR guild_id = ?) ORDER BY id",
                (guild_id, guild_id),
            ).fetchall()
            return [Ticket(**dict(r)) for r in rows]

        return await self._run(op)

    async def claim_ticket(self, ticket_id: int, user_id: int, *, force: bool = False) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "UPDATE tickets SET claimed_by = ? WHERE id = ? AND status = 'open' "
                "AND (claimed_by IS NULL OR ?)",
                (user_id, ticket_id, int(force)),
            )
            return cur.rowcount > 0

        return await self._run(op)

    async def close_ticket(self, ticket_id: int, closed_by: int, reason: str) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "UPDATE tickets SET status = 'closed', closed_at = ?, closed_by = ?, close_reason = ? "
                "WHERE id = ? AND status = 'open'",
                (utcnow(), closed_by, reason or None, ticket_id),
            )
            return cur.rowcount > 0

        return await self._run(op)

    async def reopen_ticket(self, ticket_id: int) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "UPDATE tickets SET status = 'open', closed_at = NULL, closed_by = NULL, "
                "close_reason = NULL WHERE id = ? AND status = 'closed'",
                (ticket_id,),
            )
            return cur.rowcount > 0

        try:
            return await self._run(op)
        except sqlite3.IntegrityError as exc:
            raise DuplicateTicketError() from exc

    async def mark_deleted(self, ticket_id: int) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "UPDATE tickets SET status = 'deleted' WHERE id = ? AND status != 'deleted'", (ticket_id,)
            )
            return cur.rowcount > 0

        return await self._run(op)

    async def restore_closed(self, ticket_id: int) -> None:
        """Undo mark_deleted when Discord refused to delete the channel."""
        await self._run(
            lambda c: c.execute(
                "UPDATE tickets SET status = 'closed' WHERE id = ? AND status = 'deleted'", (ticket_id,)
            )
        )

    # ----- ticket members ----------------------------------------------------

    async def add_member(self, ticket_id: int, user_id: int) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "INSERT OR IGNORE INTO ticket_members (ticket_id, user_id) VALUES (?, ?)",
                (ticket_id, user_id),
            )
            return cur.rowcount > 0

        return await self._run(op)

    async def remove_member(self, ticket_id: int, user_id: int) -> bool:
        def op(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "DELETE FROM ticket_members WHERE ticket_id = ? AND user_id = ?", (ticket_id, user_id)
            )
            return cur.rowcount > 0

        return await self._run(op)

    async def list_members(self, ticket_id: int) -> list[int]:
        def op(conn: sqlite3.Connection) -> list[int]:
            rows = conn.execute(
                "SELECT user_id FROM ticket_members WHERE ticket_id = ? ORDER BY user_id", (ticket_id,)
            ).fetchall()
            return [r["user_id"] for r in rows]

        return await self._run(op)