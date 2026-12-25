"""The list of clips and what happened to each one."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

# ready -> posting -> posted | partial | failed | check.  held = needs a person.  expired = too old.
FIELDS = """id INTEGER PRIMARY KEY, creator TEXT, created REAL, score REAL, title TEXT, caption TEXT,
status TEXT, note TEXT DEFAULT '', post_key TEXT, request_id TEXT, tried REAL, posted REAL"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self._run(f"CREATE TABLE IF NOT EXISTS clips ({FIELDS})")

    def _run(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def add(self, creator, score, title, caption, status, note="", created=None) -> int:
        with self.lock:
            return self.db.execute(
                "INSERT INTO clips (creator, created, score, title, caption, status, note) VALUES (?,?,?,?,?,?,?)",
                (creator, created or time.time(), score, title, caption, status, note)).lastrowid

    def update(self, cid, **kw):
        self._run(f"UPDATE clips SET {', '.join(k + '=?' for k in kw)} WHERE id=?", (*kw.values(), cid))

    def get(self, cid):
        return next(iter(self._run("SELECT * FROM clips WHERE id=?", (cid,))), None)

    def with_status(self, *status):
        return self._run(f"SELECT * FROM clips WHERE status IN ({','.join('?' * len(status))}) "
                         "ORDER BY score DESC, id", status)

    def recent(self, n=30):
        return self._run("SELECT * FROM clips ORDER BY id DESC LIMIT ?", (n,))

    def tried_since(self, t) -> list:
        return self._run("SELECT * FROM clips WHERE tried > ? ORDER BY tried DESC", (t,))
