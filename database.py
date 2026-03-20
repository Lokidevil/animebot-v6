"""
Database layer - SQLite
auto_mode values:
  "off"      -> nothing automatic
  "whitelist"-> only animes in the whitelist table
  "all"      -> every new episode detected
"""
import logging
import os
import sqlite3
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)
_DB_PATH = "animebot.db"


class Database:
    def __init__(self, path: str = _DB_PATH):
        self.path = path
        self._conn: Optional[sqlite3.Connection] = None

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def _exec(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        conn = self._get_conn()
        cur = conn.cursor()
        cur.execute(sql, params)
        conn.commit()
        return cur

    def _fetchone(self, sql: str, params: tuple = ()):
        cur = self._get_conn().cursor()
        cur.execute(sql, params)
        return cur.fetchone()

    def _fetchall(self, sql: str, params: tuple = ()) -> list:
        cur = self._get_conn().cursor()
        cur.execute(sql, params)
        return cur.fetchall()

    # ── schema ───────────────────────────────────────────────────────────────

    def initialize(self):
        schema = """
        CREATE TABLE IF NOT EXISTS config (
            key   TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS users (
            user_id    INTEGER PRIMARY KEY,
            username   TEXT,
            expires_at TEXT,
            added_by   INTEGER,
            added_at   TEXT
        );

        CREATE TABLE IF NOT EXISTS following (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER,
            anime_slug TEXT,
            anime_name TEXT,
            added_at   TEXT,
            UNIQUE(user_id, anime_slug)
        );

        CREATE TABLE IF NOT EXISTS whitelist (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            anime_slug TEXT UNIQUE,
            anime_name TEXT,
            added_at   TEXT
        );

        CREATE TABLE IF NOT EXISTS seen_episodes (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            anime_slug TEXT,
            episode    TEXT,
            seen_at    TEXT,
            UNIQUE(anime_slug, episode)
        );

        CREATE TABLE IF NOT EXISTS download_queue (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            anime_slug  TEXT,
            anime_name  TEXT,
            episode     TEXT,
            status      TEXT DEFAULT 'pending',
            created_at  TEXT,
            updated_at  TEXT
        );
        """
        conn = self._get_conn()
        conn.executescript(schema)
        conn.commit()
        # Default auto_mode = off
        self._exec("INSERT OR IGNORE INTO config(key,value) VALUES('auto_mode','off')")
        logger.info("Database initialized")

    # ── config ───────────────────────────────────────────────────────────────

    async def get_config(self, key: str) -> Optional[str]:
        row = self._fetchone("SELECT value FROM config WHERE key=?", (key,))
        return row["value"] if row else None

    async def set_config(self, key: str, value: str):
        self._exec("INSERT OR REPLACE INTO config(key,value) VALUES(?,?)", (key, value))

    # ── users ────────────────────────────────────────────────────────────────

    async def add_user(self, user_id: int, username: str, expires_at: Optional[datetime], added_by: int):
        exp = expires_at.isoformat() if expires_at else None
        now = datetime.now(timezone.utc).isoformat()
        self._exec(
            "INSERT OR REPLACE INTO users(user_id,username,expires_at,added_by,added_at) VALUES(?,?,?,?,?)",
            (user_id, username, exp, added_by, now)
        )

    async def remove_user(self, user_id: int):
        self._exec("DELETE FROM users WHERE user_id=?", (user_id,))

    async def get_user(self, user_id: int):
        return self._fetchone("SELECT * FROM users WHERE user_id=?", (user_id,))

    async def list_users(self) -> list:
        return self._fetchall("SELECT * FROM users ORDER BY added_at DESC")

    async def is_authorized(self, user_id: int) -> bool:
        from config import ADMIN_ID
        if user_id == ADMIN_ID:
            return True
        row = self._fetchone("SELECT expires_at FROM users WHERE user_id=?", (user_id,))
        if not row:
            return False
        if row["expires_at"] is None:
            return True
        exp = datetime.fromisoformat(row["expires_at"])
        return datetime.now(timezone.utc) < exp

    async def get_expired_users(self) -> list:
        now = datetime.now(timezone.utc).isoformat()
        return self._fetchall(
            "SELECT user_id FROM users WHERE expires_at IS NOT NULL AND expires_at < ?", (now,)
        )

    # ── whitelist ────────────────────────────────────────────────────────────

    async def whitelist_add(self, slug: str, name: str):
        now = datetime.now(timezone.utc).isoformat()
        self._exec(
            "INSERT OR IGNORE INTO whitelist(anime_slug,anime_name,added_at) VALUES(?,?,?)",
            (slug, name, now)
        )

    async def whitelist_remove(self, slug: str):
        self._exec("DELETE FROM whitelist WHERE anime_slug=?", (slug,))

    async def whitelist_list(self) -> list:
        return self._fetchall("SELECT * FROM whitelist ORDER BY added_at")

    async def whitelist_slugs(self) -> set:
        rows = self._fetchall("SELECT anime_slug FROM whitelist")
        return {r["anime_slug"] for r in rows}

    async def is_whitelisted(self, slug: str) -> bool:
        row = self._fetchone("SELECT id FROM whitelist WHERE anime_slug=?", (slug,))
        return row is not None

    # ── following ────────────────────────────────────────────────────────────

    async def add_following(self, user_id: int, slug: str, name: str):
        now = datetime.now(timezone.utc).isoformat()
        self._exec(
            "INSERT OR IGNORE INTO following(user_id,anime_slug,anime_name,added_at) VALUES(?,?,?,?)",
            (user_id, slug, name, now)
        )

    async def remove_following(self, user_id: int, slug: str):
        self._exec("DELETE FROM following WHERE user_id=? AND anime_slug=?", (user_id, slug))

    async def get_following(self, user_id: int) -> list:
        return self._fetchall(
            "SELECT * FROM following WHERE user_id=? ORDER BY added_at", (user_id,)
        )

    async def get_followers(self, slug: str) -> list:
        return self._fetchall("SELECT user_id FROM following WHERE anime_slug=?", (slug,))

    async def get_all_followed_slugs(self) -> set:
        rows = self._fetchall("SELECT DISTINCT anime_slug FROM following")
        return {r["anime_slug"] for r in rows}

    # ── seen episodes ─────────────────────────────────────────────────────────

    async def mark_seen(self, slug: str, episode: str):
        now = datetime.now(timezone.utc).isoformat()
        try:
            self._exec(
                "INSERT INTO seen_episodes(anime_slug,episode,seen_at) VALUES(?,?,?)",
                (slug, episode, now)
            )
        except Exception:
            pass

    async def is_seen(self, slug: str, episode: str) -> bool:
        row = self._fetchone(
            "SELECT id FROM seen_episodes WHERE anime_slug=? AND episode=?", (slug, episode)
        )
        return row is not None

    # ── download queue ────────────────────────────────────────────────────────

    async def queue_episode(self, slug: str, name: str, episode: str) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self._exec(
            "INSERT OR IGNORE INTO download_queue(anime_slug,anime_name,episode,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?)",
            (slug, name, episode, "pending", now, now)
        )
        return cur.lastrowid

    async def update_queue_status(self, row_id: int, status: str):
        now = datetime.now(timezone.utc).isoformat()
        self._exec(
            "UPDATE download_queue SET status=?,updated_at=? WHERE id=?",
            (status, now, row_id)
        )
