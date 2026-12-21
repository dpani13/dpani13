"""Posting clips to Instagram Reels with Meta's official Instagram API (free).

Needs an Instagram Professional account (Business or Creator) linked to a
Facebook Page. One-time setup (see README, "Instagram posting"):
    start.bat instagram

Upload steps (Meta's resumable upload, so the video goes straight from your PC):
    1. create a Reel container      POST graph.facebook.com/{ig_id}/media  upload_type=resumable
    2. send the video bytes         POST rupload.facebook.com/ig-api-upload/{ver}/{container}
    3. wait until it's processed    GET  graph.facebook.com/{container}?fields=status_code
    4. publish                      POST graph.facebook.com/{ig_id}/media_publish
"""
import json
import time
from pathlib import Path

import requests

from .posting import QuotaError, mark_posted, read_info, set_status
from .util import log

NAME = "instagram"
GRAPH = "https://graph.facebook.com"
RUPLOAD = "https://rupload.facebook.com/ig-api-upload"
# Meta error codes that mean "slow down / limit reached, try later".
LIMIT_CODES = {4, 17, 32, 613, 9, 368, 2207042}


class GraphError(Exception):
    def __init__(self, err):
        self.code = err.get("code")
        self.sub = err.get("error_subcode")
        msg = err.get("error_user_msg") or err.get("message") or str(err)
        super().__init__(f"{msg} (code {self.code}{'/' + str(self.sub) if self.sub else ''})")


def _check(r):
    try:
        data = r.json()
    except ValueError:
        r.raise_for_status()
        raise RuntimeError(f"unexpected reply from Instagram: {r.text[:200]}")
    if isinstance(data, dict) and "error" in data:
        e = GraphError(data["error"])
        if e.code in LIMIT_CODES or e.sub in LIMIT_CODES:
            raise QuotaError(str(e))
        raise e
    return data


class Client:
    def __init__(self, ig_id, username, token, version):
        self.ig_id, self.username, self.token, self.v = ig_id, username, token, version

    def get(self, path, **params):
        return _check(requests.get(f"{GRAPH}/{self.v}/{path}",
                                   params={**params, "access_token": self.token}, timeout=30))

    def post(self, path, **data):
        return _check(requests.post(f"{GRAPH}/{self.v}/{path}",
                                    data={**data, "access_token": self.token}, timeout=60))


# ---------------------------------------------------------------- sign-in
def _settings(data_dir):
    return Path(data_dir) / "instagram.json"


def connect(data_dir, version=None):
    f = _settings(data_dir)
    if not f.exists():
        raise RuntimeError("Instagram isn't connected yet; run: start.bat instagram")
    s = json.loads(f.read_text())
    return Client(s["ig_id"], s["username"], s["token"], version or s.get("version", "v24.0"))


def account_name(client):
    return "@" + client.username


def setup(root, data_dir, version):
    print("""
Connect Instagram (see 'Instagram posting' in README.md for the full steps).
You need three things from developers.facebook.com:
  1. your app's App ID
  2. your app's App Secret   (App settings -> Basic -> App secret -> Show)
  3. an access token from the Graph API Explorer with these permissions:
     instagram_basic, instagram_content_publish, pages_show_list,
     pages_read_engagement, business_management
""")
    app_id = input("App ID: ").strip()
    secret = input("App Secret: ").strip()
    short = input("Access token: ").strip()
    if not (app_id and secret and short):
        log(NAME, "all three are needed; nothing saved")
        return 1
    base = f"{GRAPH}/{version}"
    try:
        # Swap the 1-hour token for a long one, then get the Page's token
        # (a Page token made from a long-lived token doesn't expire).
        long = _check(requests.get(f"{base}/oauth/access_token", params={
            "grant_type": "fb_exchange_token", "client_id": app_id,
            "client_secret": secret, "fb_exchange_token": short}, timeout=30))["access_token"]
        pages = _check(requests.get(f"{base}/me/accounts", params={
            "fields": "name,access_token,instagram_business_account{id,username}",
            "access_token": long, "limit": 100}, timeout=30)).get("data", [])
    except Exception as e:
        log(NAME, f"couldn't connect: {e}")
        return 1
    linked = [p for p in pages if p.get("instagram_business_account")]
    if not linked:
        log(NAME, "none of your Facebook Pages has a linked Instagram Professional account. "
                  "Link one (Instagram app -> Settings -> Account type and tools / Facebook Page) "
                  "and make sure you ticked that Page when creating the token.")
        return 1
    if len(linked) == 1:
        pick = linked[0]
    else:
        for i, p in enumerate(linked, 1):
            print(f"  {i}. @{p['instagram_business_account'].get('username')}  (Page: {p['name']})")
        pick = linked[int(input("Which account number? ").strip() or 1) - 1]
    ig = pick["instagram_business_account"]
    _settings(data_dir).write_text(json.dumps({
        "ig_id": ig["id"], "username": ig.get("username", ig["id"]),
        "token": pick["access_token"], "version": version}, indent=2))
    client = connect(data_dir, version)
    try:
        lim = client.get(f"{client.ig_id}/content_publishing_limit", fields="quota_usage,config")
        log(NAME, f"publishing limit check ok: {lim.get('data', [{}])[0]}")
    except Exception as e:
        log(NAME, f"connected, but couldn't read the posting limit ({e})")
    log(NAME, f"connected to Instagram {account_name(client)}")
    return 0


# ---------------------------------------------------------------- captions
def make_caption(info, cfg, title=None):
    from .youtube import make_title
    ch = info["channel"]
    title = title or make_title(info, cfg["youtube_title"], shorts_tag=False)
    tags = " ".join(f"#{t}" for t in [ch, "kick", "clips", "reels", "livestream", "streamer"])
    return cfg["instagram_caption"].format(title=title, channel=ch,
                                           link=f"kick.com/{ch}", tags=tags)[:2200]


# ---------------------------------------------------------------- upload
def post_clip(client, folder, cfg, title=None):
    """Uploads one clip folder as a Reel. Returns the Instagram link."""
    folder = Path(folder)
    info = read_info(folder)
    video = folder / "vertical.mp4"
    caption = make_caption(info, cfg, title)
    set_status(folder, NAME, {"status": "posting"})

    # 1. container
    c = client.post(f"{client.ig_id}/media", media_type="REELS", upload_type="resumable",
                    caption=caption, share_to_feed="true" if cfg["instagram_share_to_feed"] else "false")
    container = c["id"]
    upload_url = c.get("uri") or f"{RUPLOAD}/{client.v}/{container}"

    # 2. bytes
    size = video.stat().st_size
    with open(video, "rb") as fh:
        r = requests.post(upload_url, data=fh, timeout=600, headers={
            "Authorization": f"OAuth {client.token}", "offset": "0", "file_size": str(size)})
    up = _check(r)
    if isinstance(up, dict) and up.get("success") is False:
        raise RuntimeError(f"video upload rejected: {up}")

    # 3. wait for Instagram to process it (usually under a minute)
    deadline = time.time() + 600
    while True:
        st = client.get(container, fields="status_code,status")
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram couldn't process the video: {st.get('status', code)}")
        if time.time() > deadline:
            raise RuntimeError("Instagram took over 10 minutes to process the video")
        time.sleep(5)

    # 4. publish
    media_id = client.post(f"{client.ig_id}/media_publish", creation_id=container)["id"]
    try:
        url = client.get(media_id, fields="permalink").get("permalink") or ""
    except Exception:
        url = ""
    url = url or f"https://www.instagram.com/{client.username}/"
    mark_posted(folder, NAME, id=media_id, url=url, caption=caption)
    return url
