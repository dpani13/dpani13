"""python -m autoclip.main [run | setup | list | post ID | drop ID]"""
from __future__ import annotations

import asyncio
import os
import queue
import shutil
import sys
import threading
import time
import tomllib
import traceback
from pathlib import Path

from . import edit, sources
from .detect import Detector
from .post import Poster, UploadPostClient, UploadPostError, profiles
from .record import SEGMENT, Recorder
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
DATA, CLIPS, ENV = ROOT / "data", ROOT / "data" / "clips", ROOT / ".env"
OFFLINE_WAIT = 60


def config() -> dict:
    return tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8-sig"))


def env() -> dict:
    if not ENV.exists():
        return {}
    pairs = (line.partition("=") for line in ENV.read_text(encoding="utf-8-sig").splitlines())
    return {k.strip(): v.strip().strip("\"'") for k, _, v in pairs if v}


def blocked(live, skip_words) -> str:
    text = " ".join([live.title, *live.tags]).lower()
    return next((w for w in skip_words if w in text), "")


class Watcher:
    """Follows one creator: waits for them to go live, records, and spots moments in chat."""

    def __init__(self, creator: dict, cfg: dict, jobs: queue.Queue):
        self.c, self.cfg, self.jobs = creator, cfg, jobs
        self.rec = Recorder(DATA / "buffer" / f"{creator['site']}_{creator['name']}")
        self.cuts: set = set()

    def say(self, text):
        print(f"[{self.c['show']}] {text}", flush=True)

    async def live(self):
        return await asyncio.to_thread(sources.get_live, self.c["site"], self.c["name"])

    async def run(self):
        while True:
            try:
                live = await self.live()
                bad = live and blocked(live, self.cfg["skip_words"])
                if live and not bad:
                    self.say(f"LIVE: {live.title}")
                    await self.follow(live)
                    self.say("Stopped watching (offline, gambling, or the connection dropped)")
                elif bad:
                    self.say(f"Live, but skipped because of '{bad}'")
            except Exception as e:
                self.say(f"Problem, trying again soon: {type(e).__name__}: {str(e)[:200]}")
            finally:
                self.rec.stop()
            await asyncio.sleep(OFFLINE_WAIT)

    async def follow(self, live):
        det = Detector(self.cfg["sensitivity"], self.cfg["min_chatters"], self.cfg["cooldown_seconds"])
        self.rec.start(live.url)
        listener = asyncio.create_task(self.listen(live, det))
        checked = started = time.time()
        fails = 0
        try:
            while True:
                await asyncio.sleep(1)
                now = time.time()
                if m := det.tick(now):
                    self.say(f"Moment! Chat was {m.score:.1f}x busier than normal ({m.mood})")
                    task = asyncio.create_task(self.cut(m))
                    self.cuts.add(task)
                    task.add_done_callback(self.cuts.discard)
                self.rec.prune()
                stalled = now - max(self.rec.last_write(), started) > 45
                if stalled or not self.rec.running() or now - checked > 120:
                    checked = now
                    live = await self.live()
                    if not live or blocked(live, self.cfg["skip_words"]):
                        return
                    if stalled or not self.rec.running():
                        # Wait longer each time in a row that nothing at all was recorded.
                        fails = 0 if self.rec.last_write() > started else fails + 1
                        wait = min(5 * 2 ** fails, 120)
                        reason = "No video came through" if fails else "Recording stopped"
                        self.say(f"{reason}, trying again in {wait} seconds. {self.rec.error()}")
                        await asyncio.sleep(wait)
                        started = time.time()
                        self.rec.start(live.url)
        finally:
            listener.cancel()
            if self.cuts:  # save moments from the last seconds of the stream
                await asyncio.gather(*self.cuts, return_exceptions=True)

    async def listen(self, live, det):
        while True:
            try:
                async for user, text in sources.chat(self.c["site"], self.c["name"], live):
                    det.add(time.time(), user, text)
            except Exception as e:
                self.say(f"Chat disconnected, reconnecting ({type(e).__name__})")
            await asyncio.sleep(5)

    async def cut(self, m):
        start, end = m.at - self.cfg["seconds_before"], m.at + self.cfg["seconds_after"]
        await asyncio.sleep(max(0, end + SEGMENT * 2 - time.time()))  # wait until that footage is saved
        raw = DATA / "raw" / f"{self.c['name']}_{int(m.at)}.mp4"
        if await asyncio.to_thread(self.rec.cut, start, end, raw):
            self.jobs.put((self.c, m, raw, end - start))
        else:
            self.say("Missed that one: not enough footage recorded yet")


def make_clip(store, cfg, creator, moment, raw, length) -> int:
    link = f"{creator['site']}.{'com' if creator['site'] == 'kick' else 'tv'}/{creator['name']}"
    title, caption = edit.write_text(creator["show"], moment.mood, link)
    words, status, note = [], "ready", ""
    try:
        words = edit.transcribe(raw, cfg["whisper_model"])
        if hit := edit.flagged(words, "", cfg["hold_words"]):
            status, note = "held", f"Someone says '{hit}'"
    except Exception as e:
        # Without a transcript nobody has checked what was said, so don't post it unseen.
        status, note = "held", f"Couldn't check the speech: {type(e).__name__}: {str(e)[:150]}"
    cid = store.add(creator["show"], moment.score, title, caption, "making", note, created=moment.at)
    try:
        edit.render(raw, CLIPS / f"{cid}.mp4", title, link, words if cfg["captions"] else [], length, cfg["zoom"])
    except Exception as e:
        store.update(cid, status="failed", note=str(e)[:300])
        raise
    store.update(cid, status=status)
    raw.unlink()
    print(f"[clip] {CLIPS / f'{cid}.mp4'} - {title} [{status}] {note}", flush=True)
    return cid


def loop(fn, pause):
    while True:
        try:
            fn()
        except Exception:
            traceback.print_exc()
        time.sleep(pause)


def setup():
    print("Upload-Post posts to YouTube, Instagram and TikTok for you.\n"
          "1. Sign up at https://www.upload-post.com\n"
          "2. Create a profile there and connect your three accounts to it\n"
          "3. Copy your API key and paste it here (or press Enter to only save clips for now)")
    key = input("API key: ").strip()
    if not key:
        return
    try:
        found = profiles(UploadPostClient(key))
    except UploadPostError as e:
        return print(f"That didn't work: {e}")
    if not found:
        return print("The key works, but there's no profile yet. Create one, then run setup again.")
    wanted = config()["posting"]["platforms"]
    name = max(found, key=lambda n: len(set(found[n]) & set(wanted)))
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(f"UPLOAD_POST_KEY={key}\nUPLOAD_POST_PROFILE={name}\n")
    missing = sorted(set(wanted) - set(found[name]))
    print(f"Saved. Posting as '{name}'." + (f" Still not connected there: {', '.join(missing)}." if missing else ""))


def run():
    cfg, keys = config(), env()
    shutil.rmtree(DATA / "raw", ignore_errors=True)
    for d in (CLIPS, DATA / "raw"):
        d.mkdir(parents=True, exist_ok=True)
    store, jobs = Store(DATA / "clips.db"), queue.Queue()
    for c in store.with_status("making"):
        store.update(c["id"], status="failed", note="Interrupted")
    poster = Poster(store, CLIPS, cfg["posting"], keys.get("UPLOAD_POST_KEY"), keys.get("UPLOAD_POST_PROFILE"))
    posting = poster.api and cfg["posting"]["enabled"]
    print("Posting is " + ("ON" if posting else f"OFF - clips are saved in {CLIPS}"))
    threading.Thread(target=loop, args=(lambda: make_clip(store, cfg["clips"], *jobs.get()), 0), daemon=True).start()
    threading.Thread(target=loop, args=(poster.tick, 20), daemon=True).start()

    async def watch():
        await asyncio.gather(*(Watcher(c, cfg["clips"], jobs).run() for c in cfg["creators"]))
    print("Watching: " + ", ".join(c["show"] for c in cfg["creators"]) + ". Press Ctrl+C to stop.", flush=True)
    asyncio.run(watch())


def main(args):
    cmd = args[0] if args else "run"
    if cmd == "run":
        try:
            run()
        except KeyboardInterrupt:
            print("Stopped.")
    elif cmd == "setup":
        setup()
    elif cmd == "list":
        for c in Store(DATA / "clips.db").recent():
            print(f"{c['id']:>4}  {c['status']:<8} {c['score']:>5.1f}x  {c['title']}  {c['note']}")
    elif cmd in ("post", "drop") and len(args) == 2 and args[1].isdigit():
        store = Store(DATA / "clips.db")
        c = store.get(int(args[1]))
        if not c or c["status"] not in ("held", "ready", "expired", "failed"):
            print("No clip with that number is waiting.")
        elif cmd == "drop":
            store.update(c["id"], status="dropped")
        else:
            store.update(c["id"], status="ready", created=time.time(), request_id=None, note="")
            print("Queued.")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
