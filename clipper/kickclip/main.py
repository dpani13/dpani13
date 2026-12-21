"""Kick auto-clipper: watches channels, spots hype moments and cuts clips.

    python run.py            watch the channels in config.json
    python run.py --test     fake stream + fake chat, to check everything works
"""
import argparse
import json
import queue
import sys
import threading
import time
from pathlib import Path

from .detector import HypeDetector
from .editor import make_clip
from .kick import ChatClient, best_variant, channel_info
from .recorder import Recorder
from .util import ffmpeg_path, log

ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "channels": ["n3on"],
    "clips_folder": "clips",
    "seconds_before": 25,
    "seconds_after": 10,
    "sensitivity": 2.5,
    "min_chat_per_second": 1.5,
    "cooldown_seconds": 60,
    "spike_window_seconds": 6,
    "baseline_seconds": 300,
    "warmup_seconds": 90,
    "max_quality": 1080,
    "vertical_layout": "blur",
    "vertical_zoom": 1.0,
    "captions": True,
    "caption_model": "small",
    "caption_language": None,
    "caption_height": 520,
    "save_original": True,
    "keep_raw": False,
    "encode_preset": "veryfast",
    "check_live_every_seconds": 60,
    "pusher": None,
}


def load_config(path):
    path = Path(path)
    if not path.exists():
        path.write_text(json.dumps(DEFAULTS, indent=2))
        log("setup", f"created {path.name}; edit it to choose channels and settings")
    user = json.loads(path.read_text(encoding="utf-8"))
    unknown = set(user) - set(DEFAULTS)
    if unknown:
        log("setup", f"ignoring unknown settings: {', '.join(sorted(unknown))}")
    return {**DEFAULTS, **{k: v for k, v in user.items() if k in DEFAULTS}}


class ClipQueue:
    """Cuts one clip at a time so encoding never swamps the computer."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.q = queue.Queue()
        self.made = 0
        threading.Thread(target=self._work, daemon=True).start()

    def add(self, job):
        self.q.put(job)

    def _work(self):
        while True:
            tag, recorder, start, end, spike = self.q.get()
            try:
                folder = make_clip(tag, recorder.segments(), start, end, spike,
                                   ROOT / self.cfg["clips_folder"], self.cfg)
                self.made += 1
                log(tag, f"CLIP SAVED -> {folder}")
            except Exception as e:
                log(tag, f"clip failed: {e}")
            finally:
                recorder.release()
                self.q.task_done()


class ChannelWatcher(threading.Thread):
    def __init__(self, slug, cfg, clips, data_dir):
        super().__init__(daemon=True)
        self.slug, self.cfg, self.clips, self.data_dir = slug.lower(), cfg, clips, data_dir

    def run(self):
        while True:
            try:
                info = channel_info(self.slug)
            except ValueError as e:
                log(self.slug, str(e))
                return
            except Exception as e:
                log(self.slug, f"couldn't reach Kick ({e}), retrying")
                time.sleep(30)
                continue
            if not info["live"] or not info["playback_url"]:
                time.sleep(self.cfg["check_live_every_seconds"])
                continue
            log(self.slug, f"LIVE: {info['title'][:70]}")
            try:
                self.watch(info)
            except Exception as e:
                log(self.slug, f"error while watching: {e}")
            log(self.slug, "stream ended or dropped; checking again")
            time.sleep(10)

    def watch(self, info, fake_chat=None, test_until=None):
        cfg = self.cfg
        det = HypeDetector(cfg)
        keep = cfg["seconds_before"] + cfg["seconds_after"] + 90
        rec = Recorder(self.slug, Path(self.data_dir) / "buffer" / self.slug, keep,
                       on_audio=det.add_audio)
        rec.start(best_variant(info["playback_url"], cfg["max_quality"]))
        if fake_chat:
            chat = fake_chat(det.add_message)
        else:
            chat = ChatClient(self.slug, info["id"], info["chatroom_id"], det.add_message,
                              self.data_dir, cfg["pusher"])
        chat.start()
        pending = []  # spikes waiting for their "after" seconds to be recorded
        last_live_check = time.time()
        try:
            while True:
                time.sleep(1)
                now = time.time()
                spike = det.tick(now)
                if spike:
                    log(self.slug, f"HYPE x{spike['score']} (chat {spike['chat_rate']}/s vs normal "
                                   f"{spike['normal_rate']}/s) - clipping")
                    rec.hold()
                    pending.append(spike)
                for s in list(pending):
                    end = s["time"] + cfg["seconds_after"]
                    if now >= end + 3:  # +3 s so the last piece is finished
                        pending.remove(s)
                        self.clips.add((self.slug, rec, s["time"] - cfg["seconds_before"], end, s))
                if test_until and now > test_until:
                    return
                if not rec.running():
                    err = rec.error_text()
                    if err:
                        log(self.slug, f"recorder stopped: {err.splitlines()[-1][:120]}")
                    # The video link expires after a while; get a fresh one.
                    info2 = channel_info(self.slug) if not test_until else None
                    if not info2 or not info2["live"]:
                        return
                    rec.stop()
                    rec.stop_event.clear()
                    rec.start(best_variant(info2["playback_url"], cfg["max_quality"]))
                if not test_until and now - last_live_check > 120:
                    last_live_check = now
                    try:
                        if not channel_info(self.slug)["live"]:
                            return
                    except Exception:
                        pass
        finally:
            for s in pending:  # finish clips already started
                self.clips.add((self.slug, rec, s["time"] - cfg["seconds_before"],
                                s["time"] + cfg["seconds_after"], s))
            if test_until:
                self.clips.q.join()
            chat.stop()
            rec.stop()


def main():
    ap = argparse.ArgumentParser(description="Kick auto-clipper")
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--test", action="store_true", help="run on a fake stream to check setup")
    args = ap.parse_args()

    ffmpeg_path()
    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)

    if args.test:
        from .selftest import run_test
        sys.exit(run_test(ROOT, data_dir))

    cfg = load_config(args.config)
    clips = ClipQueue(cfg)
    if not cfg["channels"]:
        sys.exit("Add at least one Kick channel name to config.json")
    log("clipper", f"watching {', '.join(cfg['channels'])} - clips go to {ROOT / cfg['clips_folder']}")
    log("clipper", "leave this window open; press Ctrl+C to stop")
    for slug in cfg["channels"]:
        ChannelWatcher(slug, cfg, clips, data_dir).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        log("clipper", f"stopped. {clips.made} clips made this session")
