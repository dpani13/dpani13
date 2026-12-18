"""Watches every channel, clips moments, posts them."""
import asyncio
import datetime as dt
import json
import time
import traceback
from pathlib import Path

from . import editor, kick, notify
from .config import DATA
from .detector import Detector
from .recorder import SEGMENT, Recorder


def _stamp(t=None):
    return dt.datetime.fromtimestamp(t or time.time()).strftime("%Y%m%d-%H%M%S")


def make_clip(cfg, rec: Recorder, moment, streamer):
    """Cuts and edits a clip around a moment. Returns (video path, info dict)."""
    c = cfg["clip"]
    t = moment["time"]
    folder = DATA / "clips" / streamer / _stamp(t)
    folder.mkdir(parents=True, exist_ok=True)
    raw, offset = rec.grab(t - c["seconds_before"], t + c["seconds_after"], folder / "raw.ts")
    if not raw:
        raise RuntimeError("no recording for that moment yet")
    duration = c["seconds_before"] + c["seconds_after"]
    out = folder / "clip.mp4"
    def title_for(transcript):
        hook = editor.hook_from(transcript, moment["top_words"])
        return cfg["title_template"].format(streamer=streamer, hook=hook).strip()
    title, transcript = editor.render(raw, offset, duration, out, title_for, vertical=c["vertical"],
                                      captions=c["captions"], whisper_model=c["whisper_model"])
    raw.unlink(missing_ok=True)
    tag = "".join(ch for ch in streamer if ch.isalnum())
    tags = [h.format(streamer_tag=tag) for h in cfg["hashtags"]]
    info = {"streamer": streamer, "title": title, "hashtags": tags, "transcript": transcript,
            "moment": moment, "file": str(out)}
    (folder / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return out, info


def _posts_today(add=0):
    f = DATA / "posted.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    today = dt.date.today().isoformat()
    d = {today: d.get(today, 0) + add}
    f.write_text(json.dumps(d))
    return d[today]


def post(cfg, video: Path, info):
    """Posts to every platform that's switched on. Returns a list of result lines."""
    results = []
    if _posts_today() >= cfg["max_posts_per_day"]:
        return [f"daily limit of {cfg['max_posts_per_day']} posts reached; saved only"]
    caption = info["title"] + "\n\n" + " ".join(info["hashtags"])
    if cfg["youtube"]["enabled"]:
        try:
            from .uploaders import youtube
            results.append("YouTube: " + youtube.upload(video, f"{info['title']} #shorts", caption,
                                                        info["hashtags"], cfg["youtube"]["privacy"]))
        except Exception as e:
            results.append(f"YouTube failed: {e}")
    if cfg["instagram"]["enabled"]:
        try:
            from .uploaders import instagram
            results.append("Instagram: " + instagram.upload(video, caption, cfg["instagram"]))
        except Exception as e:
            results.append(f"Instagram failed: {e}")
    if cfg["tiktok"]["enabled"]:
        try:
            from .uploaders import tiktok
            results.append(tiktok.upload(video, caption, cfg["tiktok"]))
        except Exception as e:
            results.append(f"TikTok failed: {e}")
    if any("failed" not in r for r in results):
        _posts_today(add=1)
    return results or ["no platforms switched on; saved only"]


async def handle_moment(cfg, rec, moment, streamer, do_post=True):
    # wait until the moment plus its after-part has been recorded
    await asyncio.sleep(cfg["clip"]["seconds_after"] + SEGMENT * 2 + 1)
    try:
        video, info = await asyncio.to_thread(make_clip, cfg, rec, moment, streamer)
        print(f"[{streamer}] clip ready: {video}\n    {info['title']}")
        results = await asyncio.to_thread(post, cfg, video, info) if do_post else ["test: not posted"]
        for r in results:
            print(f"    {r}")
        notify.discord(cfg["discord_webhook"],
                       f"🎬 **{info['title']}**\nchat: {moment['rate']} msg/s (normal {moment['baseline']})\n"
                       + "\n".join(results))
        return video
    except Exception:
        print(f"[{streamer}] couldn't make that clip:\n{traceback.format_exc()}")


async def watch(cfg, slug):
    rec, stop, chat_task, det = None, None, None, None
    next_check, last_prune = 0, 0
    while True:
        now = time.time()
        if now >= next_check:
            next_check = now + cfg["check_live_every_seconds"]
            try:
                info = await asyncio.to_thread(kick.channel_info, slug)
            except Exception as e:
                print(f"[{slug}] couldn't reach Kick: {e}")
                info = None
            if info and info["live"] and not (rec and rec.running):
                print(f"[{slug}] LIVE: {info['title']} — recording and watching chat")
                if stop:
                    stop.set()
                rec = Recorder(["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10",
                                "-i", info["playback_url"]], DATA / "buffer" / slug,
                               cfg["clip"]["buffer_minutes"]).start()
                det = Detector(cfg["detector"])
                stop = asyncio.Event()
                chat_task = asyncio.create_task(kick.chat(info["channel_id"], info["chatroom_id"], det.add, stop))
            elif info and not info["live"] and rec:
                print(f"[{slug}] went offline")
                rec.stop()
                stop.set()
                rec = None
        if det and rec:
            m = det.check()
            if m:
                print(f"[{slug}] MOMENT: chat at {m['rate']} msg/s (normal {m['baseline']}), "
                      f"{m['clip_calls']} 'clip' calls, spamming {m['top_words']}")
                asyncio.create_task(handle_moment(cfg, rec, m, slug))
            if now - last_prune > 30:
                rec.prune()
                last_prune = now
        await asyncio.sleep(1)



async def run(cfg):
    print(f"Watching {', '.join(cfg['channels'])}. Press Ctrl+C to stop.")
    on = [p for p in ("youtube", "instagram", "tiktok") if cfg[p]["enabled"]]
    print("Posting to: " + (", ".join(on) if on else "nowhere yet (clips are saved in clipper_data/clips)"))
    await asyncio.gather(*(watch(cfg, s) for s in cfg["channels"]))


async def selftest(cfg):
    """Fake stream + fake chat, to check recording, spotting and editing work on this computer."""
    cfg["detector"].update(warmup_seconds=5, cooldown_seconds=999)
    cfg["clip"].update(seconds_before=10, seconds_after=4)
    src = ["-re", "-f", "lavfi", "-i",
           "testsrc2=size=1280x720:rate=30[out0];sine=frequency=330:sample_rate=44100[out1]"]
    rec = Recorder(src, DATA / "buffer" / "selftest", 1,
                   ["-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-c:a", "aac"]).start()
    det = Detector(cfg["detector"])
    print("Recording a test pattern; fake chat goes wild after 15 seconds...")
    t0, task = time.time(), None
    while time.time() - t0 < 40 and not task:
        el = time.time() - t0
        for _ in range(1 if el < 15 else 25):
            det.add("LMAO CLIP IT 💀" if el >= 15 else "hello chat")
        m = det.check()
        if m:
            print(f"Spotted the moment {el:.0f}s in: {m}")
            task = asyncio.create_task(handle_moment(cfg, rec, m, "selftest", do_post=False))
        await asyncio.sleep(1)
    video = await task if task else None
    rec.stop()
    print("TEST PASSED: " + str(video) if video and Path(video).exists() else "TEST FAILED")
    return bool(video)
