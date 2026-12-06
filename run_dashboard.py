from __future__ import annotations

import logging

import uvicorn

from warera_assistant.config import Settings


if __name__ == "__main__":
    settings = Settings.from_env()
    logging.basicConfig(level=getattr(logging, settings.log_level, logging.INFO))
    uvicorn.run(
        "warera_assistant.dashboard:app",
        host=settings.dashboard_host,
        port=settings.dashboard_port,
        reload=False,
    )
