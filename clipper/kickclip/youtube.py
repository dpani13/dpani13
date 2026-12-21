"""Posting clips to YouTube Shorts with the official YouTube Data API (free).

One-time setup (see README, "YouTube posting"):
    start.bat youtube        signs in to your channel in the browser

Each clip folder's info.json records what happened:
    "youtube": {"status": "posted", "url": "...", ...}   or "waiting" / "failed" / "skipped"
"""
import random
import time
from pathlib import Path

from .posting import NeedsSignIn, QuotaError, mark_posted, read_info, set_status
from .util import log

NAME = "youtube"

SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly"]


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
    ch = channel_name(connect(data_dir))
    log("youtube", f"connected to YouTube channel: {ch}")
    return 0


def connect(data_dir):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    token = _paths(data_dir)
    if not token.exists():
        raise RuntimeError("YouTube isn't connected yet; run: start.bat youtube")
    creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if not creds.valid:
        try:
            creds.refresh(Request())
        except Exception as e:
            if _is_signin_error(e):
                raise NeedsSignIn(SIGNIN_EXPIRED) from e
            raise
        token.write_text(creds.to_json())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


SIGNIN_EXPIRED = ("YouTube sign-in expired (Google does this every 7 days while your Google app "
                  "is in Testing). Run: start.bat youtube   Waiting clips will post after that.")


def _is_signin_error(e):
    from google.auth.exceptions import RefreshError
    return isinstance(e, RefreshError) or "invalid_grant" in str(e)


def account_name(svc):
    return channel_name(svc)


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


def make_title(info, template=None, shorts_tag=True):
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
    if shorts_tag and "#shorts" not in t.lower():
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


def post_clip(svc, folder, cfg, title=None):
    """Uploads one clip folder as a Short. Returns the YouTube link."""
    info = read_info(folder)
    title = title or make_title(info, cfg["youtube_title"])
    if "#shorts" not in title.lower():
        title = (title + " #shorts")[:100]
    set_status(folder, NAME, {"status": "posting"})
    try:
        vid = upload(svc, Path(folder) / "vertical.mp4", title, make_description(info, cfg),
                     [info["channel"], "kick", "shorts", "clips"], cfg["youtube_privacy"],
                     cfg["youtube_category"])
    except Exception as e:
        if _is_signin_error(e):
            raise NeedsSignIn(SIGNIN_EXPIRED) from e
        raise
    url = f"https://youtube.com/shorts/{vid}"
    extra = {}
    if cfg["youtube_privacy"] != "private":
        time.sleep(3)
        if actual_privacy(svc, vid) == "private":
            extra["note"] = "YouTube kept it private: your Google app needs its free audit"
            log(NAME, "YouTube kept this upload PRIVATE because your Google app isn't verified yet. "
                      "See 'Going public' in README.md. You can make it public in YouTube Studio.")
    mark_posted(folder, NAME, id=vid, url=url, title=title, **extra)
    return url
