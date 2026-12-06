from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    discord_bot_token: str
    test_guild_id: int | None
    warera_api_key: str | None
    warera_user_id: str | None
    warera_country_id: str | None
    warera_mu_id: str | None
    database_path: Path
    watch_interval_seconds: int
    max_watches_per_guild: int
    api_timeout_seconds: float
    log_level: str
    dashboard_host: str
    dashboard_port: int

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        raw_guild = os.getenv("TEST_GUILD_ID", "").strip()
        return cls(
            discord_bot_token=os.getenv("DISCORD_BOT_TOKEN", "").strip(),
            test_guild_id=int(raw_guild) if raw_guild else None,
            warera_api_key=os.getenv("WARERA_API_KEY", "").strip() or None,
            warera_user_id=os.getenv("WARERA_USER_ID", "").strip() or None,
            warera_country_id=os.getenv("WARERA_COUNTRY_ID", "").strip() or None,
            warera_mu_id=os.getenv("WARERA_MU_ID", "").strip() or None,
            database_path=Path(os.getenv("DATABASE_PATH", "./data/warera_assistant.sqlite3")),
            watch_interval_seconds=max(60, int(os.getenv("WATCH_INTERVAL_SECONDS", "900"))),
            max_watches_per_guild=max(1, int(os.getenv("MAX_WATCHES_PER_GUILD", "50"))),
            api_timeout_seconds=max(5.0, float(os.getenv("API_TIMEOUT_SECONDS", "25"))),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            dashboard_host=os.getenv("DASHBOARD_HOST", "127.0.0.1"),
            dashboard_port=int(os.getenv("DASHBOARD_PORT", "8000")),
        )
