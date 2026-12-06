from __future__ import annotations

import asyncio
import logging

from warera_assistant.api import WarEraAPI
from warera_assistant.bot import create_bot
from warera_assistant.config import Settings
from warera_assistant.database import Database


async def main() -> None:
    settings = Settings.from_env()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    if not settings.discord_bot_token:
        raise SystemExit("DISCORD_BOT_TOKEN is missing. Copy .env.example to .env and set it.")

    db = Database(settings.database_path)
    db.initialize()
    api = WarEraAPI(settings)
    await api.start()
    bot = create_bot(api, db, settings)
    try:
        await bot.start(settings.discord_bot_token)
    finally:
        await bot.close()
        await api.close()


if __name__ == "__main__":
    asyncio.run(main())
