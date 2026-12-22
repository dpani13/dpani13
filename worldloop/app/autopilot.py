"""Two background loops: one makes Reels, one posts them and collects results."""
from __future__ import annotations

import datetime as dt
import threading
import time
import traceback
from pathlib import Path

from .finish import finish
from .instagram import Instagram, InstagramError
from .learn import weights
from .render import FPS, Waiting, quality_warning
from .store import Store
from .worlds import new_idea

SLOT_GRACE = 3600  # a slot missed by more than an hour (PC off) is skipped, not posted late


class Autopilot:
    def __init__(self, store: Store, ig: Instagram, renderer, reels: Path):
        self.store, self.ig, self.renderer, self.reels = store, ig, renderer, reels
        self.last_refresh = self.last_metrics = 0.0

    def video(self, rid: int) -> Path:
        return self.reels / f"{rid}.mp4"

    def start(self):
        for r in self.store.list("rendering"):
            self.store.update(r["id"], status="queued", message="Restarted")
        for fn, pause in ((self.make_tick, 3), (self.post_tick, 15)):
            threading.Thread(target=self._loop, args=(fn, pause), daemon=True).start()

    @staticmethod
    def _loop(fn, pause):
        while True:
            try:
                fn()
            except Exception:
                traceback.print_exc()
            time.sleep(pause)

    # ---------- making ----------
    def add_idea(self) -> int:
        posted = self.store.list("posted")
        recent = [r["idea"] for r in self.store.list(limit=40)]
        return self.store.add(new_idea(recent, weights(posted, time.time())))

    def make_tick(self):
        queued = self.store.list("queued", oldest_first=True, limit=1)
        s = self.store.settings()
        if s["make_enabled"] and not queued:
            since = self.store.kv_get("make_since", 0)  # failures before it was last switched on don't count
            last = [r for r in self.store.list(limit=3) if r["id"] > since]
            if len(last) == 3 and all(r["status"] == "failed" for r in last):
                self.store.save_settings({"make_enabled": False})
                self.store.kv_set("make_error", "Paused after 3 failed renders: " + last[0]["message"])
            elif len(self.store.list("queued", "rendering", "review", "approved")) < s["queue_size"]:
                self.add_idea()
        queued = self.store.list("queued", oldest_first=True, limit=1)
        if queued:
            r = queued[0]
            try:
                self.renderer.ready(r["id"], len(r["idea"]["prompts"]))
            except Waiting as e:
                self.store.update(r["id"], only_if=("queued",), message=str(e))
                return
            self.render(r)

    def render(self, reel: dict):
        rid, idea = reel["id"], reel["idea"]
        if not self.store.update(rid, only_if=("queued",), status="rendering",
                                 message="Starting", progress=0):
            return
        try:
            shots, total = [], len(idea["prompts"])
            for i, prompt in enumerate(idea["prompts"]):
                def progress(p, i=i):
                    self.store.update(rid, progress=round(.9 * (i + p) / total, 3),
                                      message=f"Rendering shot {i + 1} of {total}")
                shots.append(self.renderer.shot(rid, i, prompt, idea["seed"] + i, progress))
            warning = next((w for w in map(quality_warning, shots) if w), "")
            self.store.update(rid, message="Adding text and sound", progress=.92)
            finish(shots, idea["hook"], idea["seed"], self.video(rid), FPS)
            self.renderer.cleanup(rid)
            # A suspicious render always waits for a person, even with approval turned off.
            auto = not self.store.settings()["need_approval"] and not warning and not self.renderer.demo
            self.store.update(rid, status="approved" if auto else "review", progress=1,
                              message="", warning=warning)
        except Exception as e:
            traceback.print_exc()
            self.store.update(rid, status="failed", message=str(e)[:300])

    # ---------- posting ----------
    def post_tick(self, now: dt.datetime | None = None):
        if not self.ig.token() or self.renderer.demo:
            return  # placeholder clips must never reach a real account
        now = now or dt.datetime.now()
        self.recover()
        if time.time() - self.last_refresh > 6 * 3600:
            self.last_refresh = time.time()
            try:
                self.ig.refresh_if_due()
            except InstagramError as e:
                self.store.kv_set("post_error", f"Token renewal failed: {e}")

        ready = self.store.list("approved", oldest_first=True)
        manual = [r for r in ready if r["post_now"]]
        if manual:
            self.post(manual[0])
        else:
            s = self.store.settings()
            if s["post_enabled"]:
                for t in s["post_times"]:
                    due = dt.datetime.combine(now.date(), dt.time.fromisoformat(t))
                    if (ready and 0 <= (now - due).total_seconds() < SLOT_GRACE
                            and self.store.claim_slot(f"{now.date()} {t}")):
                        self.post(ready[0])
                        break
        if time.time() - self.last_metrics > 6 * 3600:
            self.last_metrics = time.time()
            self.collect_metrics()

    def post(self, reel: dict):
        rid = reel["id"]
        if not self.store.update(rid, only_if=("approved",), status="posting", post_now=0,
                                 container_id=None, publish_tried=0, message="Uploading to Instagram"):
            return
        try:
            cid = self.ig.upload(self.video(rid), self.store.get(rid)["caption"])
            # Recorded before publishing, so a crash here can never cause a double post.
            self.store.update(rid, container_id=cid, publish_tried=1, message="Publishing")
            try:
                media_id = self.ig.publish(cid)
            except Exception as e:
                if isinstance(e, InstagramError) and not e.uncertain:
                    raise
                return  # may have gone through: stays "posting" until recover() asks Instagram
            self._posted(rid, media_id)
        except Exception as e:
            self.store.update(rid, status="approved", message=f"Not posted: {e}"[:300])
            self.store.kv_set("post_error", str(e)[:300])

    def _posted(self, rid, media_id):
        self.store.update(rid, status="posted", media_id=media_id, posted_at=time.time(), message="")
        self.store.kv_set("post_error", "")

    def recover(self):
        """Settle posts interrupted by a crash or lost connection."""
        for r in self.store.list("posting"):
            if not r["publish_tried"]:
                self.store.update(r["id"], status="approved", message="Upload was interrupted")
                continue
            try:
                status = self.ig.container_status(r["container_id"])
            except InstagramError as e:
                if e.uncertain:
                    continue  # still offline; try again next time
                status = "UNKNOWN"
            if status == "PUBLISHED":
                self._posted(r["id"], None)
            else:
                self.store.update(r["id"], status="check",
                                  message="Connection dropped while publishing. Check your Instagram page.")

    def collect_metrics(self):
        for r in self.store.list("posted"):
            if r["media_id"] and time.time() - r["posted_at"] < 30 * 86400:
                try:
                    self.store.update(r["id"], metrics=self.ig.metrics(r["media_id"]), metrics_at=time.time())
                except InstagramError as e:
                    print(f"[worldloop] No stats for reel {r['id']}: {e}")
