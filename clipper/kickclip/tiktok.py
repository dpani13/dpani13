"""Posting clips to TikTok with TikTok's official Content Posting API (free).

One-time setup (see README, "TikTok posting"):
    start.bat tiktok         signs in to your TikTok account in the browser

Two ways to post (config "tiktok_post_as"):
    "draft"   the clip lands in your TikTok inbox; open TikTok, add a sound if you
              like, and tap Post. Works on public accounts before TikTok approves your app.
    "direct"  posted straight to your profile. Until TikTok approves your app in its
              review, this only works if your TikTok account is set to private.

Upload steps:
    1. (direct) check what the account allows   POST /v2/post/publish/creator_info/query/
    2. start the upload                         POST /v2/post/publish/video/init/  or  .../inbox/video/init/
    3. send the video in pieces                 PUT  upload_url   (Content-Range)
    4. wait for TikTok to finish                POST /v2/post/publish/status/fetch/
"""
import base64
import hashlib
import http.server
import json
import secrets
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

from .posting import QuotaError, mark_posted, read_info, set_status
from .util import log

NAME = "tiktok"
API = "https://open.tiktokapis.com"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
SCOPES = "user.info.basic,video.upload,video.publish"
REDIRECT_PORT = 8723
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback/"
LIMIT_ERRORS = {"rate_limit_exceeded", "spam_risk_too_many_posts", "spam_risk_too_many_pending_share",
                "reached_active_user_cap"}
MIN_CHUNK, MAX_CHUNK = 5 * 1024 * 1024, 64 * 1024 * 1024


class TikTokError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(f"{message or code} ({code})")


def _check(r):
    try:
        data = r.json()
    except ValueError:
        raise RuntimeError(f"unexpected reply from TikTok ({r.status_code}): {r.text[:200]}")
    err = data.get("error") or {}
    code = err.get("code", "ok")
    if code != "ok":
        if code in LIMIT_ERRORS:
            raise QuotaError(f"{err.get('message') or code}")
        raise TikTokError(code, err.get("message"))
    if "access_token" in data:  # oauth replies aren't wrapped in data/error
        return data
    return data.get("data", {})


# ---------------------------------------------------------------- sign-in
def _settings(data_dir):
    return Path(data_dir) / "tiktok.json"


class Client:
    def __init__(self, data_dir):
        self.file = _settings(data_dir)
        if not self.file.exists():
            raise RuntimeError("TikTok isn't connected yet; run: start.bat tiktok")
        self.s = json.loads(self.file.read_text())
        self.lock = threading.Lock()
        self.name = self.s.get("display_name") or "your TikTok account"

    def token(self):
        """Access tokens last a few hours; refresh shortly before they expire."""
        with self.lock:
            if time.time() < self.s["expires_at"] - 300:
                return self.s["access_token"]
            if time.time() > self.s.get("refresh_expires_at", 1e12):
                raise RuntimeError("TikTok sign-in expired; run: start.bat tiktok")
            r = requests.post(f"{API}/v2/oauth/token/", timeout=30, data={
                "client_key": self.s["client_key"], "client_secret": self.s["client_secret"],
                "grant_type": "refresh_token", "refresh_token": self.s["refresh_token"]})
            _save_tokens(self.s, _check(r))
            self.file.write_text(json.dumps(self.s, indent=2))
            return self.s["access_token"]

    def call(self, path, body):
        r = requests.post(f"{API}{path}", json=body, timeout=60, headers={
            "Authorization": f"Bearer {self.token()}",
            "Content-Type": "application/json; charset=UTF-8"})
        return _check(r)


def _save_tokens(s, t):
    now = time.time()
    s["access_token"] = t["access_token"]
    s["refresh_token"] = t.get("refresh_token", s.get("refresh_token"))  # it rotates: keep the new one
    s["expires_at"] = now + int(t.get("expires_in", 7200))
    if t.get("refresh_expires_in"):
        s["refresh_expires_at"] = now + int(t["refresh_expires_in"])
    s["open_id"] = t.get("open_id", s.get("open_id"))


def connect(data_dir):
    c = Client(data_dir)
    c.token()
    return c


def account_name(client):
    return client.name


def setup(root, data_dir):
    print(f"""
Connect TikTok (see 'TikTok posting' in README.md for the full steps).
From your app at developers.tiktok.com you need the Client key and Client secret,
and this redirect URI must be added under Login Kit:  {REDIRECT_URI}
""")
    key = input("Client key: ").strip()
    secret = input("Client secret: ").strip()
    if not (key and secret):
        log(NAME, "both are needed; nothing saved")
        return 1

    # PKCE: TikTok desktop apps use a hex SHA-256 of the verifier as the challenge.
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = hashlib.sha256(verifier.encode()).hexdigest()
    state = secrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_key": key, "scope": SCOPES, "response_type": "code",
        "redirect_uri": REDIRECT_URI, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})

    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in q or "error" in q:
                got.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "TikTok connected. You can close this tab." if "code" in got else "Sign-in didn't finish."
            self.wfile.write(f"<h2 style='font-family:sans-serif'>{msg}</h2>".encode())

        def log_message(self, *a):
            pass

    try:
        server = http.server.HTTPServer(("127.0.0.1", REDIRECT_PORT), Handler)
    except OSError:
        log(NAME, f"port {REDIRECT_PORT} is busy; close other programs using it and try again")
        return 1
    log(NAME, "a browser window will open: log in to TikTok and tap Authorize")
    log(NAME, f"if it doesn't open, paste this link into your browser:\n{url}")
    webbrowser.open(url)
    deadline = time.time() + 300
    server.timeout = 2
    while not got and time.time() < deadline:
        server.handle_request()
    server.server_close()
    if "code" not in got:
        log(NAME, f"sign-in didn't complete: {got.get('error_description') or got.get('error') or 'timed out'}")
        return 1
    if got.get("state") != state:
        log(NAME, "sign-in reply didn't match (state); please try again")
        return 1

    try:
        t = _check(requests.post(f"{API}/v2/oauth/token/", timeout=30, data={
            "client_key": key, "client_secret": secret, "code": got["code"],
            "grant_type": "authorization_code", "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier}))
    except Exception as e:
        log(NAME, f"couldn't finish sign-in: {e}")
        return 1
    s = {"client_key": key, "client_secret": secret}
    _save_tokens(s, t)
    _settings(data_dir).write_text(json.dumps(s, indent=2))
    try:
        r = requests.get(f"{API}/v2/user/info/", params={"fields": "open_id,display_name"},
                         headers={"Authorization": f"Bearer {s['access_token']}"}, timeout=30)
        s["display_name"] = _check(r).get("user", {}).get("display_name", "")
    except Exception:
        pass
    _settings(data_dir).write_text(json.dumps(s, indent=2))
    log(NAME, f"connected to TikTok account: {s.get('display_name') or '(name not shared)'}")
    return 0


# ---------------------------------------------------------------- captions
def make_caption(info, cfg, title=None):
    from .youtube import make_title
    ch = info["channel"]
    title = title or make_title(info, cfg["youtube_title"], shorts_tag=False)
    tags = " ".join(f"#{t}" for t in [ch, "kick", "clips", "fyp", "streamer"])
    return cfg["tiktok_caption"].format(title=title, channel=ch, link=f"kick.com/{ch}", tags=tags)[:2200]


# ---------------------------------------------------------------- upload
def chunk_plan(size):
    """TikTok's rules: a video up to 64 MB can go in one piece; bigger ones in
    pieces of 5-64 MB, with the last piece taking the remainder."""
    if size <= MAX_CHUNK:
        return size, 1
    chunk = 10 * 1024 * 1024
    return chunk, size // chunk


def post_clip(client, folder, cfg, title=None):
    """Sends one clip to TikTok. Returns a link (or where to find it) for the log."""
    try:
        return _post_clip(client, folder, cfg, title)
    except TikTokError as e:
        if e.code == "unaudited_client_can_only_post_to_private_accounts":
            raise RuntimeError("TikTok hasn't approved your app for public posting yet. Set "
                               "\"tiktok_post_as\": \"draft\" in config.json, or make your TikTok account "
                               "private, or apply for TikTok's review (see README)") from e
        if e.code in ("scope_not_authorized", "access_token_invalid", "scope_permission_missed"):
            raise RuntimeError(f"TikTok permission problem ({e.code}); run: start.bat tiktok") from e
        raise


def _post_clip(client, folder, cfg, title=None):
    folder = Path(folder)
    info = read_info(folder)
    video = folder / "vertical.mp4"
    size = video.stat().st_size
    chunk, count = chunk_plan(size)
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk,
              "total_chunk_count": count}
    direct = cfg["tiktok_post_as"] == "direct"
    caption = make_caption(info, cfg, title)
    set_status(folder, NAME, {"status": "posting"})
    note = None

    if direct:
        creator = client.call("/v2/post/publish/creator_info/query/", {})
        options = creator.get("privacy_level_options") or ["SELF_ONLY"]
        privacy = cfg["tiktok_privacy"]
        if privacy not in options:
            note = f"'{privacy}' not allowed for this account/app yet; posted as {options[-1]}"
            log(NAME, note)
            privacy = "SELF_ONLY" if "SELF_ONLY" in options else options[-1]
        max_len = creator.get("max_video_post_duration_sec")
        if max_len and info.get("clip_seconds", 0) > max_len:
            raise RuntimeError(f"clip is longer than this account may post ({max_len}s)")
        init = client.call("/v2/post/publish/video/init/", {
            "post_info": {"title": caption, "privacy_level": privacy,
                          "disable_duet": False, "disable_stitch": False,
                          "disable_comment": bool(creator.get("comment_disabled")),
                          "video_cover_timestamp_ms": 1000},
            "source_info": source})
    else:
        init = client.call("/v2/post/publish/inbox/video/init/", {"source_info": source})

    publish_id, upload_url = init["publish_id"], init["upload_url"]
    with open(video, "rb") as fh:
        for i in range(count):
            start = i * chunk
            end = size - 1 if i == count - 1 else start + chunk - 1
            fh.seek(start)
            data = fh.read(end - start + 1)
            r = requests.put(upload_url, data=data, timeout=600, headers={
                "Content-Type": "video/mp4", "Content-Length": str(len(data)),
                "Content-Range": f"bytes {start}-{end}/{size}"})
            if r.status_code not in (200, 201, 206):
                raise RuntimeError(f"TikTok rejected the upload (HTTP {r.status_code}): {r.text[:200]}")

    deadline = time.time() + 600
    while True:
        st = client.call("/v2/post/publish/status/fetch/", {"publish_id": publish_id})
        status = st.get("status")
        if status in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            break
        if status == "FAILED":
            raise RuntimeError(f"TikTok couldn't post it: {st.get('fail_reason', 'unknown reason')}")
        if time.time() > deadline:
            raise RuntimeError("TikTok took over 10 minutes to process the video")
        time.sleep(5)

    # (TikTok really does spell this field "publicaly".)
    ids = st.get("publicaly_available_post_id") or st.get("publicly_available_post_id") or []
    url = f"https://www.tiktok.com/@/video/{ids[0]}" if ids else "TikTok app"
    extra = {"publish_id": publish_id, "url": url, "caption": caption,
             "as": "direct" if direct else "draft"}
    if ids:
        extra["post_id"] = str(ids[0])
    if note:
        extra["note"] = note
    if not direct:
        extra["note"] = "sent to your TikTok inbox: open TikTok and tap Post"
        log(NAME, "clip sent to your TikTok inbox. Open the TikTok app to post it.")
    mark_posted(folder, NAME, **extra)
    return url
