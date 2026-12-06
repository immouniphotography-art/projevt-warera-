from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .formatting import utc_now


@dataclass(frozen=True)
class Change:
    id: int
    player_id: str
    username: str
    field: str
    old_value: str
    new_value: str
    changed_at: str


class Database:
    """SQLite storage for watchlists, observations, changes and alert channels."""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=20)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def initialize(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS watch_entries (
                    guild_id TEXT NOT NULL,
                    player_id TEXT NOT NULL,
                    added_by TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (guild_id, player_id)
                );
                CREATE INDEX IF NOT EXISTS idx_watch_player ON watch_entries(player_id);

                CREATE TABLE IF NOT EXISTS alert_channels (
                    guild_id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS player_state (
                    player_id TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    checked_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS player_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    player_id TEXT NOT NULL,
                    username TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    captured_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_snapshot_player_time
                    ON player_snapshots(player_id, captured_at DESC);

                CREATE TABLE IF NOT EXISTS player_changes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    player_id TEXT NOT NULL,
                    username TEXT NOT NULL,
                    field TEXT NOT NULL,
                    old_value TEXT NOT NULL,
                    new_value TEXT NOT NULL,
                    changed_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_changes_time
                    ON player_changes(changed_at DESC);
                """
            )

    def add_watch(self, guild_id: str, player_id: str, added_by: str) -> bool:
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO watch_entries(guild_id, player_id, added_by, created_at) VALUES(?,?,?,?)",
                (guild_id, player_id, added_by, utc_now()),
            )
            return cur.rowcount > 0

    def remove_watch(self, guild_id: str, player_id: str) -> bool:
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                "DELETE FROM watch_entries WHERE guild_id=? AND player_id=?",
                (guild_id, player_id),
            )
            return cur.rowcount > 0

    def count_watches(self, guild_id: str) -> int:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM watch_entries WHERE guild_id=?", (guild_id,)
            ).fetchone()
            return int(row["n"])

    def list_watch_entries(self, guild_id: str | None = None) -> list[dict[str, Any]]:
        sql = """
            SELECT w.guild_id, w.player_id, w.added_by, w.created_at,
                   s.username, s.checked_at
            FROM watch_entries w
            LEFT JOIN player_state s ON s.player_id=w.player_id
        """
        params: tuple[Any, ...] = ()
        if guild_id is not None:
            sql += " WHERE w.guild_id=?"
            params = (guild_id,)
        sql += " ORDER BY COALESCE(s.username, w.player_id) COLLATE NOCASE"
        with closing(self._connect()) as conn, conn:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def unique_watched_players(self) -> list[dict[str, str]]:
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                """
                SELECT w.player_id, COALESCE(s.username, w.player_id) AS username
                FROM watch_entries w
                LEFT JOIN player_state s ON s.player_id=w.player_id
                GROUP BY w.player_id
                ORDER BY w.player_id
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def guilds_watching(self, player_id: str) -> list[str]:
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                "SELECT guild_id FROM watch_entries WHERE player_id=?", (player_id,)
            ).fetchall()
            return [str(row["guild_id"]) for row in rows]

    def set_alert_channel(self, guild_id: str, channel_id: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                INSERT INTO alert_channels(guild_id, channel_id, updated_at) VALUES(?,?,?)
                ON CONFLICT(guild_id) DO UPDATE SET
                    channel_id=excluded.channel_id, updated_at=excluded.updated_at
                """,
                (guild_id, channel_id, utc_now()),
            )

    def get_alert_channel(self, guild_id: str) -> str | None:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT channel_id FROM alert_channels WHERE guild_id=?", (guild_id,)
            ).fetchone()
            return str(row["channel_id"]) if row else None

    def record_observation(
        self, player_id: str, username: str, payload: dict[str, Any]
    ) -> list[Change]:
        """Persist one poll; return field-level changes from the previous poll."""
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        now = utc_now()
        changes: list[Change] = []
        with closing(self._connect()) as conn, conn:
            previous = conn.execute(
                "SELECT payload FROM player_state WHERE player_id=?", (player_id,)
            ).fetchone()
            old_payload = json.loads(previous["payload"]) if previous else None

            conn.execute(
                "INSERT INTO player_snapshots(player_id, username, payload, captured_at) VALUES(?,?,?,?)",
                (player_id, username, encoded, now),
            )

            if old_payload is not None:
                all_fields = sorted(set(old_payload) | set(payload))
                for field in all_fields:
                    before, after = old_payload.get(field), payload.get(field)
                    if before != after:
                        cur = conn.execute(
                            """INSERT INTO player_changes
                               (player_id, username, field, old_value, new_value, changed_at)
                               VALUES(?,?,?,?,?,?)""",
                            (
                                player_id,
                                username,
                                field,
                                json.dumps(before, ensure_ascii=False, default=str),
                                json.dumps(after, ensure_ascii=False, default=str),
                                now,
                            ),
                        )
                        changes.append(
                            Change(
                                id=int(cur.lastrowid),
                                player_id=player_id,
                                username=username,
                                field=field,
                                old_value=json.dumps(before, ensure_ascii=False, default=str),
                                new_value=json.dumps(after, ensure_ascii=False, default=str),
                                changed_at=now,
                            )
                        )

            conn.execute(
                """
                INSERT INTO player_state(player_id, username, payload, checked_at) VALUES(?,?,?,?)
                ON CONFLICT(player_id) DO UPDATE SET
                    username=excluded.username,
                    payload=excluded.payload,
                    checked_at=excluded.checked_at
                """,
                (player_id, username, encoded, now),
            )
        return changes

    def list_changes(
        self, *, guild_id: str | None = None, player_id: str | None = None, limit: int = 20
    ) -> list[Change]:
        sql = "SELECT DISTINCT c.* FROM player_changes c"
        clauses: list[str] = []
        params: list[Any] = []
        if guild_id is not None:
            sql += " JOIN watch_entries w ON w.player_id=c.player_id"
            clauses.append("w.guild_id=?")
            params.append(guild_id)
        if player_id is not None:
            clauses.append("c.player_id=?")
            params.append(player_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY c.changed_at DESC, c.id DESC LIMIT ?"
        params.append(max(1, min(int(limit), 100)))
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [Change(**dict(row)) for row in rows]

    def summary(self) -> dict[str, int]:
        with closing(self._connect()) as conn, conn:
            watched = conn.execute("SELECT COUNT(*) AS n FROM watch_entries").fetchone()["n"]
            players = conn.execute("SELECT COUNT(DISTINCT player_id) AS n FROM watch_entries").fetchone()["n"]
            changes = conn.execute("SELECT COUNT(*) AS n FROM player_changes").fetchone()["n"]
            guilds = conn.execute("SELECT COUNT(DISTINCT guild_id) AS n FROM watch_entries").fetchone()["n"]
        return {
            "watch_entries": int(watched),
            "unique_players": int(players),
            "changes": int(changes),
            "guilds": int(guilds),
        }
