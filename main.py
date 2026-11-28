"""Tixora entry point. Run with: python main.py"""

from __future__ import annotations

import logging
import sys

import discord

from tixora.bot import TixoraBot
from tixora.config import ConfigError, load_config


def main() -> int:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    discord.utils.setup_logging(level=config.log_level, root=True)
    log = logging.getLogger("tixora")

    bot = TixoraBot(config)
    try:
        # Logging is already configured above, so discord.py must not add a second handler.
        bot.run(config.token, log_handler=None)
    except discord.LoginFailure:
        log.critical("Discord rejected the token. Check DISCORD_TOKEN in your .env file.")
        return 1
    except discord.PrivilegedIntentsRequired:
        log.critical(
            "Enable 'Server Members Intent' and 'Message Content Intent' in the Discord "
            "Developer Portal (your application > Bot), then start Tixora again."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
