"""Process-level configuration loaded from environment variables / .env.

Per-server settings (log channel, support roles, ...) live in the database and
are managed with the /ticket and /ticket-settings slash commands.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDER_TOKEN = "paste-your-bot-token-here"


class ConfigError(Exception):
    """Raised when the environment configuration is missing or invalid."""


@dataclass(frozen=True)
class Config:
    token: str = field(repr=False)  # never show the token in logs or tracebacks
    database_path: Path
    transcript_dir: Path
    dev_guild_id: int | None
    log_level: int


def _resolve_path(value: str) -> Path:
    """Relative paths are resolved from the project folder, not the current directory."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_config(env_file: Path | None = None) -> Config:
    load_dotenv(env_file or PROJECT_ROOT / ".env")

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token or token == PLACEHOLDER_TOKEN:
        raise ConfigError("DISCORD_TOKEN is not set. Copy .env.example to .env and add your bot token.")

    raw_guild = os.getenv("DEV_GUILD_ID", "").strip()
    if raw_guild and not (raw_guild.isascii() and raw_guild.isdigit()):
        raise ConfigError("DEV_GUILD_ID must be a numeric server ID, or left empty.")

    level_name = os.getenv("LOG_LEVEL", "").strip().upper() or "INFO"
    if level_name not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ConfigError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL.")

    return Config(
        token=token,
        database_path=_resolve_path(os.getenv("DATABASE_PATH", "").strip() or "data/tixora.db"),
        transcript_dir=_resolve_path(os.getenv("TRANSCRIPT_DIR", "").strip() or "data/transcripts"),
        dev_guild_id=int(raw_guild) if raw_guild else None,
        log_level=getattr(logging, level_name),
    )
