"""The list of clips, kept in a small SQLite file."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

class Store:
    def __init__(self, path: Path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            "create table if not exists clips (id integer primary key autoincrement, created real,"
            " status text, progress real default 0, message text default '', subject text, move text,"
            " look text, fmt text, seconds integer, seed integer, has_image integer default 0,"
            " speed text default 'fast', started real, took real)")
        # Anything caught mid-render by a shutdown goes back in the queue.
        self.db.execute("update clips set status='queued', progress=0 where status='rendering'")
        self.db.commit()

    def add(self, **fields) -> int:
        fields = {"created": time.time(), "status": "queued", **fields}
        keys = ",".join(fields)
        with self.lock:
            cur = self.db.execute(f"insert into clips ({keys}) values ({','.join('?' * len(fields))})",
                                  tuple(fields.values()))
            self.db.commit()
            return cur.lastrowid

    def update(self, cid: int, **fields) -> bool:
        sets = ",".join(f"{k}=?" for k in fields)
        with self.lock:
            cur = self.db.execute(f"update clips set {sets} where id=?", (*fields.values(), cid))
            self.db.commit()
            return cur.rowcount > 0

    def get(self, cid: int):
        with self.lock:
            row = self.db.execute("select * from clips where id=?", (cid,)).fetchone()
        return dict(row) if row else None

    def list(self, limit: int = 200) -> list[dict]:
        with self.lock:
            rows = self.db.execute("select * from clips order by id desc limit ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def next_queued(self):
        with self.lock:
            row = self.db.execute("select * from clips where status='queued' order by id limit 1").fetchone()
        return dict(row) if row else None

    def delete(self, cid: int) -> bool:
        with self.lock:
            cur = self.db.execute("delete from clips where id=?", (cid,))
            self.db.commit()
            return cur.rowcount > 0
