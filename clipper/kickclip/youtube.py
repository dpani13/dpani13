"""Posting clips to YouTube Shorts with the official YouTube Data API (free).

One-time setup (see README, "YouTube posting"):
    start.bat youtube        signs in to your channel in the browser

Each clip folder's info.json records what happened:
    "youtube": {"status": "posted", "url": "...", ...}   or "waiting" / "failed" / "skipped"
"""
import datetime as dt
import json
import random
import threading
import time
from pathlib import Path

from .util import log

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly"]


class QuotaError(Exception):
    pass


# ---------------------------------------------------------------- sign-in
def _paths(data_dir):
    return Path(data_dir) / "youtube_token.json"


def setup(root, data_dir):
    """Opens the browser so you can let the clipper upload to your channel."""
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        log("youtube", "missing packages; run start.bat again so it can install them")
        return 1
    secret = Path(root) / "client_secret.json"
    if not secret.exists():
        log("youtube", f"put the file you downloaded from Google Cloud here first: {secret}")
        log("youtube", "(see 'YouTube posting' in README.md for how to get it)")
        return 1
    flow = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES)
    log("youtube", "a browser window will open: pick the channel to post to and click Allow")
    creds = flow.run_local_server(port=0, prompt="consent", open_browser=True)
    _paths(data_dir).write_text(creds.to_json())
    ch = channel_name(_service(data_dir))
    log("youtube", f"connected to YouTube channel: {ch}")
    return 0


def _service(data_dir):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    token = _paths(data_dir)
    if not token.exists():
        raise RuntimeError("YouTube isn't connected yet; run: start.bat youtube")
    creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if not creds.valid:
        creds.refresh(Request())
        token.write_text(creds.to_json())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def channel_name(svc):
    items = svc.channels().list(part="snippet", mine=True).execute().get("items", [])
    return items[0]["snippet"]["title"] if items else "(no channel on this Google account)"


# ---------------------------------------------------------------- titles
LAUGH = {"lmao", "lmaoo", "lmaooo", "lmaoooo", "lol", "lmfao", "kekw", "omegalul", "😂", "🤣", "dead", "💀"}
SHOCK = {"no", "way", "wtf", "omg", "bro", "broooo", "nah", "hell", "😱", "🤯", "😳"}
HYPE = {"w", "ww", "www", "🔥", "insane", "crazy", "pog", "poggers", "sheesh", "goat"}

TITLES = {
    "laugh": ["{Ch} couldn't stop laughing 😂", "Chat was CRYING at this 💀", "{Ch} had chat dying 😂"],
    "shock": ["{Ch} couldn't believe this 😳", "NO WAY this happened on {Ch}'s stream 😱",
              "Chat went silent... then exploded 🤯"],
    "hype": ["{Ch} went CRAZY on stream 🔥", "This {Ch} moment is insane 🔥", "Chat spammed W for this 🔥"],
    "any": ["{Ch} live moment 👀", "Chat went crazy for this one 👀", "{Ch} on stream be like 😭"],
}


def make_title(info, template=None):
    ch = info["channel"]
    Ch = ch[:1].upper() + ch[1:]
    words = set(info.get("top_chat_words", [])[:6])
    mood = ("laugh" if words & LAUGH else "shock" if words & SHOCK
            else "hype" if words & HYPE else "any")
    if template:
        t = template
    else:
        t = random.Random(info.get("time", 0)).choice(TITLES[mood])
    t = t.format(Ch=Ch, channel=ch, stream_title=info.get("stream_title", ""))
    if "#shorts" not in t.lower():
        t += " #shorts"
    return t[:100]


def make_description(info, cfg):
    ch = info["channel"]
    tags = " ".join(f"#{t}" for t in [ch, "kick", "shorts", "clips", "livestream"])
    return cfg["youtube_description"].format(channel=ch, link=f"https://kick.com/{ch}", tags=tags)


# ---------------------------------------------------------------- upload
def upload(svc, video, title, description, tags, privacy, category):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    body = {
        "snippet": {"title": title, "description": description, "tags": tags,
                    "categoryId": str(category)},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = svc.videos().insert(part="snippet,status", body=body, media_body=media)
    resp, tries = None, 0
    while resp is None:
        try:
            _, resp = req.next_chunk()
        except HttpError as e:
            reason = str(e)
            if "quotaExceeded" in reason or "uploadLimitExceeded" in reason:
                raise QuotaError(reason)
            if e.resp.status in (500, 502, 503, 504) and tries < 5:
                tries += 1
                time.sleep(2 ** tries)
                continue
            raise
    return resp["id"]


def actual_privacy(svc, video_id):
    try:
        items = svc.videos().list(part="status", id=video_id).execute().get("items", [])
        return items[0]["status"]["privacyStatus"] if items else None
    except Exception:
        return None


# ---------------------------------------------------------------- background poster
def _read(folder):
    return json.loads((folder / "info.json").read_text(encoding="utf-8"))


def _write(folder, info):
    (folder / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")


def posted_today(clips_root):
    today = dt.date.today().isoformat()
    n = 0
    for f in Path(clips_root).glob("*/*/info.json"):
        try:
            y = json.loads(f.read_text(encoding="utf-8")).get("youtube", {})
        except Exception:
            continue
        if y.get("status") == "posted" and y.get("posted_at", "").startswith(today):
            n += 1
    return n


def post_clip(svc, folder, cfg, title=None):
    """Uploads one clip folder. Returns the YouTube link."""
    info = _read(folder)
    title = title or make_title(info, cfg["youtube_title"])
    vid = upload(svc, folder / "vertical.mp4", title, make_description(info, cfg),
                 [info["channel"], "kick", "shorts", "clips"], cfg["youtube_privacy"],
                 cfg["youtube_category"])
    url = f"https://youtube.com/shorts/{vid}"
    info["youtube"] = {"status": "posted", "id": vid, "url": url, "title": title,
                       "posted_at": dt.datetime.now().isoformat(timespec="seconds")}
    _write(folder, info)
    if cfg["youtube_privacy"] != "private":
        time.sleep(3)
        if actual_privacy(svc, vid) == "private":
            info["youtube"]["note"] = "YouTube kept it private: your Google app needs its free audit"
            _write(folder, info)
            log("youtube", "YouTube kept this upload PRIVATE because your Google app isn't verified yet. "
                           "See 'Going public' in README.md. You can make it public in YouTube Studio.")
    return url


class YouTubePoster:
    """In auto mode, uploads each new clip; retries the next day if over quota."""

    def __init__(self, cfg, data_dir, clips_root):
        self.cfg, self.data_dir, self.clips_root = cfg, data_dir, Path(clips_root)
        self.lock = threading.Lock()
        self.blocked_until = 0.0
        self.svc = None
        try:
            self.svc = _service(data_dir)
            log("youtube", f"auto-posting to: {channel_name(self.svc)} "
                           f"(as {cfg['youtube_privacy']}, max {cfg['youtube_max_per_day']}/day)")
        except Exception as e:
            log("youtube", f"posting off: {e}")
        threading.Thread(target=self._retry_loop, daemon=True).start()

    def new_clip(self, folder):
        info = _read(folder)
        info["youtube"] = {"status": "waiting"}
        _write(folder, info)
        threading.Thread(target=self._try, args=(folder,), daemon=True).start()

    def _try(self, folder):
        if not self.svc or time.time() < self.blocked_until:
            return
        with self.lock:
            if posted_today(self.clips_root) >= self.cfg["youtube_max_per_day"]:
                log("youtube", "daily limit reached; this clip will post tomorrow")
                return
            try:
                url = post_clip(self.svc, folder, self.cfg)
                log("youtube", f"POSTED -> {url}")
            except QuotaError:
                self.blocked_until = time.time() + 3600 * 6
                log("youtube", "YouTube's daily upload allowance is used up; will retry later")
            except Exception as e:
                info = _read(folder)
                info["youtube"] = {"status": "failed", "error": str(e)[:300]}
                _write(folder, info)
                log("youtube", f"upload failed: {str(e)[:150]}")

    def _retry_loop(self):
        while True:
            time.sleep(1800)
            if not self.svc:
                continue
            for f in sorted(self.clips_root.glob("*/*/info.json")):
                try:
                    if json.loads(f.read_text(encoding="utf-8")).get("youtube", {}).get("status") == "waiting":
                        self._try(f.parent)
                except Exception:
                    pass
