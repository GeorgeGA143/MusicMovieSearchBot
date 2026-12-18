import fcntl
from contextlib import asynccontextmanager
from pathlib import Path
from time import time

import aiosqlite


class Storage:
    def __init__(self, db):
        self.db = db
        self.prune_after = 0

    @classmethod
    @asynccontextmanager
    async def open(cls, directory: Path, bot_id: int):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (directory / f"{bot_id}.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit("Этот бот уже запущен.") from None
            async with aiosqlite.connect(directory / f"{bot_id}.sqlite3", isolation_level=None) as db:
                await db.executescript("""
                    CREATE TABLE IF NOT EXISTS updates (id INTEGER PRIMARY KEY, seen INTEGER NOT NULL);
                    CREATE INDEX IF NOT EXISTS updates_seen ON updates(seen);
                    CREATE TABLE IF NOT EXISTS media (key TEXT PRIMARY KEY, file_id TEXT NOT NULL);
                """)
                yield cls(db)

    async def claim(self, update_id):
        now = int(time())
        if now >= self.prune_after:
            self.prune_after = now + 3600
            await self.db.execute("DELETE FROM updates WHERE seen < ?", (now - 172800,))
        async with self.db.execute("INSERT OR IGNORE INTO updates VALUES (?, ?)", (update_id, now)) as cur:
            return cur.rowcount == 1

    async def lookup(self, key):
        async with self.db.execute("SELECT file_id FROM media WHERE key=?", (key,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else None

    async def save(self, key, file_id):
        await self.db.execute("INSERT OR REPLACE INTO media VALUES (?, ?)", (key, file_id))

    async def forget(self, key):
        await self.db.execute("DELETE FROM media WHERE key=?", (key,))
