"""Application entry point for the Python Discord runtime."""
from __future__ import annotations

import asyncio
import logging
import sys

from config import ConfigurationError, Settings
from .discord_client import create_bot


async def _run(settings: Settings) -> None:
    bot = create_bot(settings)
    try:
        await bot.start(settings.discord_token, reconnect=True)
    finally:
        await bot.close()


def main() -> int:
    try:
        settings = Settings.from_environment()
    except ConfigurationError as error:
        print(f"[Kirin Bots] Configuration error: {error}", file=sys.stderr)
        return 2

    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logger = logging.getLogger("kirin_bot")

    try:
        asyncio.run(_run(settings))
    except KeyboardInterrupt:
        logger.info("Shutdown requested from console.")
        return 0
    except Exception:
        logger.exception("Discord runtime stopped unexpectedly.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
