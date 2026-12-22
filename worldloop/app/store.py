"""SQLite storage. Everything survives a restart."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path

# queued -> rendering -> review -> approved -> posting -> posted
# side states: failed (render error), rejected, check (may already be on Instagram)
FIELDS = {"status", "idea", "caption", "message", "progress", "warning", "container_id",
          "publish_tried", "media_id", "posted_at", "metrics", "metrics_at", "post_now"}
JSON_FIELDS = {"idea", "metrics"}
DEFAULTS = {
    "make_enabled": False,     # keep the queue topped up
    "post_enabled": False,     # publish at the times below
    "need_approval": True,
    "local_size": "large",     # free rendering on this PC
    "quality": "720p",         # paid cloud rendering
    "monthly_limit": None,     # optional, in US dollars; None means no limit
    "queue_size": 5,
    "post_times": ["18:00"],   # this computer's local time
}


class Store:
    def __init__(self, path: Path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS reels(
              id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL, status TEXT, idea TEXT,
              caption TEXT, message TEXT DEFAULT '', progress REAL DEFAULT 0, warning TEXT DEFAULT '',
              container_id TEXT, publish_tried INTEGER DEFAULT 0, media_id TEXT, posted_at REAL,
              metrics TEXT, metrics_at REAL, post_now INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS slots(slot TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS spend(id INTEGER PRIMARY KEY AUTOINCREMENT, month TEXT, usd REAL);
            CREATE TABLE IF NOT EXISTS jobs(reel INTEGER, shot INTEGER, job TEXT, PRIMARY KEY(reel, shot));
        """)

    @staticmethod
    def _row(r):
        d = dict(r)
        for f in JSON_FIELDS:
            d[f] = json.loads(d[f]) if d[f] else None
        return d

    def add(self, idea: dict) -> int:
        with self.lock:
            return self.db.execute(
                "INSERT INTO reels(created_at,status,idea,caption,message) VALUES(?,?,?,?,?)",
                (time.time(), "queued", json.dumps(idea), idea["caption"], "Waiting to render")).lastrowid

    def get(self, rid: int):
        with self.lock:
            r = self.db.execute("SELECT * FROM reels WHERE id=?", (rid,)).fetchone()
        return self._row(r) if r else None

    def list(self, *statuses, oldest_first=False, limit=200):
        where = f"WHERE status IN ({','.join('?' * len(statuses))})" if statuses else ""
        order = "ASC" if oldest_first else "DESC"
        with self.lock:
            rows = self.db.execute(
                f"SELECT * FROM reels {where} ORDER BY id {order} LIMIT ?", (*statuses, limit)).fetchall()
        return [self._row(r) for r in rows]

    def update(self, rid: int, only_if: tuple | None = None, **fields) -> bool:
        """Update a reel; with only_if, only when its status is one of those."""
        assert fields.keys() <= FIELDS
        vals = [json.dumps(v) if k in JSON_FIELDS else v for k, v in fields.items()]
        sql = f"UPDATE reels SET {','.join(k + '=?' for k in fields)} WHERE id=?"
        vals.append(rid)
        if only_if:
            sql += f" AND status IN ({','.join('?' * len(only_if))})"
            vals.extend(only_if)
        with self.lock:
            return self.db.execute(sql, vals).rowcount == 1

    def kv_get(self, k, default=None):
        with self.lock:
            r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else default

    def kv_set(self, k, v):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, json.dumps(v)))

    def settings(self) -> dict:
        return {**DEFAULTS, **self.kv_get("settings", {})}

    def save_settings(self, new: dict) -> dict:
        s = self.settings()
        for k in ("make_enabled", "post_enabled", "need_approval"):
            if k in new:
                if not isinstance(new[k], bool):
                    raise ValueError(f"{k} must be true or false.")
                s[k] = new[k]
        if "queue_size" in new:
            if type(new["queue_size"]) is not int:
                raise ValueError("Queue size must be a whole number.")
            s["queue_size"] = min(max(new["queue_size"], 1), 30)
        if "local_size" in new:
            if new["local_size"] not in ("small", "large"):
                raise ValueError("Picture size must be small or large.")
            s["local_size"] = new["local_size"]
        if "quality" in new:
            if new["quality"] not in ("720p", "1080p"):
                raise ValueError("Quality must be 720p or 1080p.")
            s["quality"] = new["quality"]
        if "monthly_limit" in new:
            limit = new["monthly_limit"]
            if limit is not None and (type(limit) not in (int, float) or not 0 <= limit <= 1000):
                raise ValueError("The monthly limit must be between $0 and $1,000, or blank for none.")
            s["monthly_limit"] = new["monthly_limit"]
        if "post_times" in new:
            times = new["post_times"]
            if not isinstance(times, list) or not all(
                    isinstance(t, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in times):
                raise ValueError("Write times like 18:00, separated by commas.")
            if len(set(times)) > 5:
                raise ValueError("Use at most 5 posting times a day.")
            s["post_times"] = sorted(set(times))
        self.kv_set("settings", s)
        return s

    def claim_slot(self, slot: str) -> bool:
        """True exactly once per slot, so a restart can't post it twice."""
        with self.lock:
            return self.db.execute("INSERT OR IGNORE INTO slots VALUES(?)", (slot,)).rowcount == 1

    # ---- money ----
    def spent(self) -> float:
        """Estimated US dollars spent this calendar month."""
        with self.lock:
            r = self.db.execute("SELECT COALESCE(SUM(usd),0) t FROM spend WHERE month=?",
                                (time.strftime("%Y-%m"),)).fetchone()
        return round(r["t"], 4)

    def reserve(self, usd: float, limit: float | None) -> int | None:
        """Record a cost before it happens, or return None if it would pass the limit."""
        with self.lock:
            if limit is not None and self.spent() + usd > limit + 1e-9:
                return None
            return self.db.execute("INSERT INTO spend(month,usd) VALUES(?,?)",
                                   (time.strftime("%Y-%m"), usd)).lastrowid

    def refund(self, spend_id: int) -> None:
        with self.lock:
            self.db.execute("DELETE FROM spend WHERE id=?", (spend_id,))

    def job(self, reel: int, shot: int):
        with self.lock:
            r = self.db.execute("SELECT job FROM jobs WHERE reel=? AND shot=?", (reel, shot)).fetchone()
        return json.loads(r["job"]) if r else None

    def save_job(self, reel: int, shot: int, job: dict) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?)", (reel, shot, json.dumps(job)))

    def drop_job(self, reel: int, shot: int | None = None) -> None:
        with self.lock:
            self.db.execute("DELETE FROM jobs WHERE reel=? AND (? IS NULL OR shot=?)", (reel, shot, shot))
