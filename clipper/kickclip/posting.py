"""Shared posting logic: per-platform daily caps, retries and status in info.json.

Each platform module (youtube.py, instagram.py) provides:
    NAME              "youtube" / "instagram"
    connect(data_dir) -> client (raises if not set up)
    account_name(client) -> str
    post_clip(client, folder, cfg, title=None) -> url   (raises QuotaError when over limit)
"""
import datetime as dt
import json
import os
import threading
import time
from pathlib import Path

from .util import log

_info_lock = threading.Lock()


class QuotaError(Exception):
    """The platform's posting allowance is used up for now."""


class NeedsSignIn(Exception):
    """The saved sign-in stopped working; the user has to connect again."""


def read_info(folder):
    with _info_lock:
        return json.loads((Path(folder) / "info.json").read_text(encoding="utf-8"))


def set_status(folder, platform, value):
    """Update one platform's entry in info.json (safe when several post at once)."""
    with _info_lock:
        f = Path(folder) / "info.json"
        info = json.loads(f.read_text(encoding="utf-8"))
        info[platform] = value
        # Write to a temp file and swap it in, so a reader never sees half a file.
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
        for attempt in range(10):
            try:
                os.replace(tmp, f)
                break
            except PermissionError:  # Windows: file briefly open elsewhere
                time.sleep(0.2)


def mark_posted(folder, platform, **fields):
    set_status(folder, platform, {"status": "posted",
                                  "posted_at": dt.datetime.now().isoformat(timespec="seconds"),
                                  **fields})


def posted_last_24h(clips_root, platform):
    cutoff = dt.datetime.now() - dt.timedelta(hours=24)
    n = 0
    for f in Path(clips_root).glob("*/*/info.json"):
        try:
            p = json.loads(f.read_text(encoding="utf-8")).get(platform, {})
            if p.get("status") == "posted" and dt.datetime.fromisoformat(p["posted_at"]) > cutoff:
                n += 1
        except Exception:
            pass
    return n


def platform_module(name):
    if name == "youtube":
        from . import youtube as m
    elif name == "instagram":
        from . import instagram as m
    elif name == "tiktok":
        from . import tiktok as m
    else:
        raise ValueError(name)
    return m


class AutoPoster:
    """Posts each new clip to one platform; clips that can't post yet retry later."""

    def __init__(self, name, cfg, data_dir, clips_root):
        self.name, self.cfg, self.clips_root = name, cfg, Path(clips_root)
        self.mod = platform_module(name)
        self.data_dir = data_dir
        self.max = cfg[f"{name}_max_per_day"]
        self.lock = threading.Lock()
        self.blocked_until = 0.0
        self.client = None
        self._connect(quiet=False)
        threading.Thread(target=self._retry_loop, daemon=True).start()

    def _connect(self, quiet=True):
        try:
            self.client = self.mod.connect(self.data_dir)
            log(self.name, f"{'reconnected' if quiet else 'auto-posting'} to: "
                           f"{self.mod.account_name(self.client)} (max {self.max} per 24h)")
        except Exception as e:
            self.client = None
            if not quiet:
                log(self.name, f"posting off: {e}")

    def new_clip(self, folder):
        set_status(folder, self.name, {"status": "waiting"})
        threading.Thread(target=self._try, args=(folder,), daemon=True).start()

    def _try(self, folder):
        if not self.client or time.time() < self.blocked_until:
            return
        with self.lock:
            if posted_last_24h(self.clips_root, self.name) >= self.max:
                log(self.name, "daily limit reached; this clip will post later")
                return
            try:
                url = self.mod.post_clip(self.client, folder, self.cfg)
                log(self.name, f"POSTED -> {url}")
            except NeedsSignIn as e:
                # Keep the clip waiting; it posts once you sign in again.
                self.client = None
                set_status(folder, self.name, {"status": "waiting"})
                log(self.name, f"POSTING PAUSED: {e}")
            except QuotaError as e:
                self.blocked_until = time.time() + 3600 * 3
                set_status(folder, self.name, {"status": "waiting"})
                log(self.name, f"posting allowance used up ({str(e)[:100]}); will retry later")
            except Exception as e:
                set_status(folder, self.name, {"status": "failed", "error": str(e)[:300]})
                log(self.name, f"post failed: {str(e)[:200]}")

    def _retry_loop(self):
        while True:
            time.sleep(1800)
            if not self.client:
                self._connect()  # picks up a fresh sign-in without restarting
            if not self.client:
                continue
            for f in sorted(self.clips_root.glob("*/*/info.json")):
                try:
                    st = json.loads(f.read_text(encoding="utf-8")).get(self.name, {}).get("status")
                except Exception:
                    continue
                if st == "waiting":
                    self._try(f.parent)
