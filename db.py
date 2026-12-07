"""Small async wrapper around stdlib sqlite3 (runs queries in a worker thread)."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    guild_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY (guild_id, key)
);
CREATE TABLE IF NOT EXISTS warns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL, reason TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_warns_user ON warns (guild_id, user_id);
CREATE TABLE IF NOT EXISTS log_channels (
    guild_id INTEGER NOT NULL, type TEXT NOT NULL, channel_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, type)
);
CREATE TABLE IF NOT EXISTS antinuke_whitelist (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS xp (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, xp INTEGER NOT NULL DEFAULT 0,
    level INTEGER NOT NULL DEFAULT 0, last_msg REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS level_roles (
    guild_id INTEGER NOT NULL, level INTEGER NOT NULL, role_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, level)
);
CREATE TABLE IF NOT EXISTS giveaways (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
    message_id INTEGER, prize TEXT NOT NULL, winners INTEGER NOT NULL, end_at REAL NOT NULL,
    host_id INTEGER NOT NULL, ended INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_giveaways_msg ON giveaways (message_id);
CREATE TABLE IF NOT EXISTS giveaway_entries (
    giveaway_id INTEGER NOT NULL, user_id INTEGER NOT NULL, PRIMARY KEY (giveaway_id, user_id)
);
CREATE TABLE IF NOT EXISTS tickets (
    channel_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL, owner_id INTEGER NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS voice_temp (
    channel_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL, owner_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS selfroles (
    guild_id INTEGER NOT NULL, role_id INTEGER NOT NULL, PRIMARY KEY (guild_id, role_id)
);
CREATE TABLE IF NOT EXISTS suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL, author_id INTEGER NOT NULL, content TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS autoresponders (
    guild_id INTEGER NOT NULL, trigger TEXT NOT NULL, response TEXT NOT NULL,
    PRIMARY KEY (guild_id, trigger)
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    message_id INTEGER, answers TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_applications_msg ON applications (message_id);
CREATE TABLE IF NOT EXISTS autopost_feeds (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
    interval INTEGER NOT NULL, next_at REAL NOT NULL, idx INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS autopost_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT, feed_id INTEGER NOT NULL, url TEXT NOT NULL, UNIQUE (feed_id, url)
);
CREATE TABLE IF NOT EXISTS invite_joins (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, inviter_id INTEGER, code TEXT,
    joined_at REAL NOT NULL, PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS msg_counts (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS voice_time (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, seconds INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS liveboards (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
    message_id INTEGER, kind TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lastfm_users (
    user_id INTEGER PRIMARY KEY, username TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS economy (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, wallet INTEGER NOT NULL DEFAULT 0,
    bank INTEGER NOT NULL DEFAULT 0, streak INTEGER NOT NULL DEFAULT 0, last_daily REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS cooldowns (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, key TEXT NOT NULL, until REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id, key)
);
CREATE TABLE IF NOT EXISTS inventory (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, item TEXT NOT NULL, qty INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id, item)
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER, channel_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    remind_at REAL NOT NULL, text TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS afk (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, reason TEXT NOT NULL, since REAL NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, title TEXT NOT NULL,
    body TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tags (
    guild_id INTEGER NOT NULL, name TEXT NOT NULL, content TEXT NOT NULL, owner_id INTEGER NOT NULL,
    uses INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, PRIMARY KEY (guild_id, name)
);
CREATE TABLE IF NOT EXISTS mod_cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL, action TEXT NOT NULL, reason TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cases_user ON mod_cases (guild_id, user_id);
CREATE TABLE IF NOT EXISTS mod_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL, note TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS temp_bans (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, unban_at REAL NOT NULL, PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS warn_actions (
    guild_id INTEGER NOT NULL, count INTEGER NOT NULL, action TEXT NOT NULL, duration INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, count)
);
CREATE TABLE IF NOT EXISTS starboard_posts (
    guild_id INTEGER NOT NULL, message_id INTEGER NOT NULL, star_message_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, message_id)
);
CREATE TABLE IF NOT EXISTS birthdays (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, day INTEGER NOT NULL, month INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS sticky (
    guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL, content TEXT NOT NULL, last_message_id INTEGER,
    PRIMARY KEY (guild_id, channel_id)
);
CREATE TABLE IF NOT EXISTS autoreacts (
    guild_id INTEGER NOT NULL, trigger TEXT NOT NULL, emoji TEXT NOT NULL, PRIMARY KEY (guild_id, trigger, emoji)
);
CREATE TABLE IF NOT EXISTS reaction_roles (
    guild_id INTEGER NOT NULL, message_id INTEGER NOT NULL, emoji TEXT NOT NULL, role_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, message_id, emoji)
);
CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, name TEXT NOT NULL, UNIQUE (user_id, name)
);
CREATE TABLE IF NOT EXISTS playlist_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, playlist_id INTEGER NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL,
    duration INTEGER
);
"""


class Database:
    def __init__(self, path) -> None:
        self.path = Path(path)
        self._conn: Optional[sqlite3.Connection] = None
        self._lock = threading.Lock()
        self._settings_cache: Dict[Tuple[int, str], str] = {}

    async def init(self) -> None:
        await asyncio.to_thread(self._open)

    def _open(self) -> None:
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)

    def _run(self, sql: str, params: Iterable[Any], mode: str):
        if self._conn is None:
            raise RuntimeError("Database.init() was not awaited")
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            if mode == "all":
                return cur.fetchall()
            if mode == "one":
                return cur.fetchone()
            if mode == "insert":
                return cur.lastrowid
            return cur.rowcount

    async def fetchall(self, sql: str, params: Iterable[Any] = ()) -> List[sqlite3.Row]:
        return await asyncio.to_thread(self._run, sql, params, "all")

    async def fetchone(self, sql: str, params: Iterable[Any] = ()) -> Optional[sqlite3.Row]:
        return await asyncio.to_thread(self._run, sql, params, "one")

    async def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        """Returns the affected row count."""
        return await asyncio.to_thread(self._run, sql, params, "rowcount")

    async def insert(self, sql: str, params: Iterable[Any] = ()) -> int:
        """Returns the new row id."""
        return await asyncio.to_thread(self._run, sql, params, "insert")

    def _run_tx(self, fn):
        if self._conn is None:
            raise RuntimeError("Database.init() was not awaited")
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                result = fn(self._conn)
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")
            return result

    async def transaction(self, fn):
        """Run fn(sqlite3.Connection) atomically in a worker thread; any exception rolls everything back."""
        return await asyncio.to_thread(self._run_tx, fn)

    async def close(self) -> None:
        if self._conn is not None:
            await asyncio.to_thread(self._conn.close)
            self._conn = None

    # ---- per-guild JSON settings (cached; single process, so the cache is always current)
    async def get_json(self, guild_id: int, key: str, default: Any = None) -> Any:
        cache_key = (guild_id, key)
        raw = self._settings_cache.get(cache_key)
        if raw is None:
            row = await self.fetchone("SELECT value FROM settings WHERE guild_id=? AND key=?", (guild_id, key))
            if row is None:
                return json.loads(json.dumps(default))
            raw = row["value"]
            self._settings_cache[cache_key] = raw
        return json.loads(raw)

    async def set_json(self, guild_id: int, key: str, value: Any) -> None:
        raw = json.dumps(value)
        await self.execute(
            "INSERT INTO settings (guild_id, key, value) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, key) DO UPDATE SET value=excluded.value",
            (guild_id, key, raw),
        )
        self._settings_cache[(guild_id, key)] = raw

    async def get_config(self, guild_id: int, key: str, defaults: Dict[str, Any]) -> Dict[str, Any]:
        """Stored dict merged over `defaults` (so newly added options always have a value)."""
        stored = await self.get_json(guild_id, key, {})
        merged = json.loads(json.dumps(defaults))
        merged.update(stored if isinstance(stored, dict) else {})
        return merged

    async def update_config(self, guild_id: int, key: str, defaults: Dict[str, Any], **changes: Any) -> Dict[str, Any]:
        cfg = await self.get_config(guild_id, key, defaults)
        cfg.update(changes)
        await self.set_json(guild_id, key, cfg)
        return cfg
