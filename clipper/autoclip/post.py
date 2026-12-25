"""Posts finished clips through Upload-Post, whose apps TikTok, YouTube and Instagram have approved."""
from __future__ import annotations

import time
import uuid
from pathlib import Path

from upload_post import UploadPostClient, UploadPostError

DAY = 86400
GIVE_UP = 1800  # stop asking about an upload after this long


def outcomes(answer: dict) -> dict[str, tuple[bool, str]]:
    """Per-platform results as {platform: (worked, link or error)}; empty while still processing."""
    res = answer.get("results")
    if isinstance(res, dict):
        res = [{"platform": k, **v} for k, v in res.items() if isinstance(v, dict)]
    out = {}
    for r in res or []:
        if isinstance(r, dict) and r.get("platform") and isinstance(r.get("success"), bool):
            detail = (r.get("post_url") or r.get("url")) if r["success"] else (r.get("error") or r.get("message"))
            out[r["platform"]] = (r["success"], str(detail or ""))
    return out


class Poster:
    def __init__(self, store, clips: Path, cfg: dict, key: str, profile: str, client=None):
        self.store, self.clips, self.cfg, self.profile = store, clips, cfg, profile
        self.api = client or (UploadPostClient(key) if key else None)

    def tick(self, now=None):
        now = now or time.time()
        for c in self.store.with_status("ready"):
            if now - c["created"] > self.cfg["expire_hours"] * 3600:
                self.store.update(c["id"], status="expired")
        if not (self.api and self.cfg["enabled"]):
            return
        busy = self.store.with_status("posting")
        for c in busy:
            self.check(c, now) if c["request_id"] else self.send(c, now)
        if busy:
            return
        tried = self.store.tried_since(now - DAY)
        if len(tried) >= self.cfg["max_per_day"] or (
                tried and now - tried[0]["tried"] < self.cfg["min_gap_minutes"] * 60):
            return
        ready = self.store.with_status("ready")
        if ready:
            self.store.update(ready[0]["id"], status="posting", post_key=str(uuid.uuid4()), tried=now)
            self.send(self.store.get(ready[0]["id"]), now)

    def send(self, c, now):
        # The key makes a repeat of the same upload safe, but Upload-Post forgets it after a day.
        if now - c["tried"] > DAY * .9:
            return self.store.update(c["id"], status="check", note="Couldn't confirm it posted. Check your accounts.")
        try:
            a = self.api.upload_video(
                self.clips / f"{c['id']}.mp4", title=c["title"], description=c["caption"], user=self.profile,
                platforms=self.cfg["platforms"], async_upload=True, idempotency_key=c["post_key"],
                tiktok_title=c["caption"], instagram_title=c["caption"], media_type="REELS",
                privacyStatus="public", selfDeclaredMadeForKids=False)
        except UploadPostError as e:
            if e.status_code is None or e.status_code >= 500 or e.status_code == 429:
                return self.store.update(c["id"], note=f"Trying again: {e}"[:300])
            print(f"[post] Clip {c['id']} was refused: {e}")
            return self.store.update(c["id"], status="failed", note=str(e)[:300])
        if a.get("request_id"):
            self.store.update(c["id"], request_id=a["request_id"], note="Processing")
        if outcomes(a):
            self.finish(c, outcomes(a), now)
        elif not a.get("request_id"):
            self.store.update(c["id"], status="check", note=f"Unexpected answer: {a}"[:300])

    def check(self, c, now):
        try:
            got = outcomes(self.api.get_status(c["request_id"]))
        except UploadPostError as e:
            got = {}
            self.store.update(c["id"], note=f"Waiting: {e}"[:300])
        if len(got) >= len(self.cfg["platforms"]) or (got and now - c["tried"] > GIVE_UP):
            self.finish(c, got, now)
        elif now - c["tried"] > GIVE_UP:
            self.store.update(c["id"], status="check", note="Couldn't confirm it posted. Check your accounts.")

    def finish(self, c, got, now):
        missing = [p for p in self.cfg["platforms"] if p not in got]
        if missing and now - c["tried"] <= GIVE_UP:
            return  # some platforms are still processing
        wins = [p for p, (ok, _) in got.items() if ok]
        note = " | ".join([f"{p}: {'posted ' if ok else 'FAILED '}{d}" for p, (ok, d) in got.items()]
                          + [f"{p}: no answer" for p in missing])
        status = "posted" if len(wins) == len(self.cfg["platforms"]) else "partial" if wins else "failed"
        self.store.update(c["id"], status=status, note=note[:900], posted=now if wins else None)
        print(f"[post] Clip {c['id']}: {note}")


def profiles(client) -> dict[str, list[str]]:
    """Each Upload-Post profile and the platforms connected to it."""
    a = client.list_users()
    rows = a.get("profiles") or a.get("users") or [] if isinstance(a, dict) else a
    return {p["username"]: [k for k, v in (p.get("social_accounts") or {}).items() if v] for p in rows}
