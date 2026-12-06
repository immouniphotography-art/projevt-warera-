from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from .api import WarEraAPI
from .database import Change, Database
from .formatting import getv, player_observation

log = logging.getLogger(__name__)


class PlayerMonitor:
    def __init__(self, api: WarEraAPI, database: Database, bot: Any, interval_seconds: int):
        self.api = api
        self.database = database
        self.bot = bot
        self.interval_seconds = interval_seconds
        self._task: asyncio.Task[None] | None = None
        self._stopping = asyncio.Event()

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stopping.clear()
            self._task = asyncio.create_task(self._run(), name="warera-player-monitor")

    async def stop(self) -> None:
        self._stopping.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def poll_once(self) -> int:
        """Check unique watched players once. Returns the number of detected changes."""
        watched = self.database.unique_watched_players()
        total_changes = 0
        for entry in watched:
            if self._stopping.is_set():
                break
            player_id = entry["player_id"]
            try:
                player = await self.api.player(player_id)
                username = str(getv(player, "username", default=player_id))
                changes = self.database.record_observation(
                    player_id, username, player_observation(player)
                )
                total_changes += len(changes)
                for change in changes:
                    await self._notify_watchers(change)
                # Small spacing between distinct player reads; the SDK also handles
                # server-provided rate-limit windows and retries.
                await asyncio.sleep(0.25)
            except Exception:
                log.exception("Could not refresh watched player %s", player_id)
        return total_changes

    async def _notify_watchers(self, change: Change) -> None:
        for guild_id in self.database.guilds_watching(change.player_id):
            channel_id = self.database.get_alert_channel(guild_id)
            if not channel_id:
                continue
            channel = self.bot.get_channel(int(channel_id))
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(int(channel_id))
                except Exception:
                    log.warning("Alert channel %s is unavailable", channel_id)
                    continue
            old_value = change.old_value
            new_value = change.new_value
            try:
                import discord

                embed = discord.Embed(
                    title=f"WarEra alert · {change.username}",
                    description=f"Player `{change.player_id}` has a recorded profile change.",
                    color=discord.Color.orange(),
                    timestamp=datetime.fromisoformat(change.changed_at),
                )
                embed.add_field(name=change.field.replace("_", " ").title(), value=f"`{old_value}` → `{new_value}`", inline=False)
                await channel.send(embed=embed)
            except Exception:
                log.exception("Could not send alert for player %s", change.player_id)

    async def _run(self) -> None:
        await self.bot.wait_until_ready()
        log.info("Player monitor started; interval=%ss", self.interval_seconds)
        while not self._stopping.is_set():
            await self.poll_once()
            try:
                await asyncio.wait_for(self._stopping.wait(), timeout=self.interval_seconds)
            except asyncio.TimeoutError:
                continue
