"""TikTok upload through the official TikTok Content Posting API."""
import json
import secrets
import time
import urllib.parse
from pathlib import Path

import requests

from ..config import DATA

API = "https://open.tiktokapis.com/v2"
TOKEN = DATA / "tiktok_token.json"


def auth(cfg):
    """Sign in once: open a link, approve, paste back the address you land on."""
    key, secret = cfg["client_key"], cfg["client_secret"]
    redirect = cfg.get("redirect_uri") or input("Redirect URI registered in your TikTok app: ").strip()
    state = secrets.token_urlsafe(16)
    url = "https://www.tiktok.com/v2/auth/authorize/?" + urllib.parse.urlencode({
        "client_key": key, "scope": "user.info.basic,video.upload,video.publish",
        "response_type": "code", "redirect_uri": redirect, "state": state})
    print("Open this link, approve, then copy the full address from the page you land on:\n\n" + url + "\n")
    back = urllib.parse.urlparse(input("Paste that address here: ").strip())
    q = urllib.parse.parse_qs(back.query)
    if q.get("state", [""])[0] != state:
        raise RuntimeError("That address doesn't match this sign-in. Try again.")
    _save(_token({"client_key": key, "client_secret": secret, "code": q["code"][0],
                  "grant_type": "authorization_code", "redirect_uri": redirect}))
    print("TikTok signed in.")


def _token(form):
    r = requests.post(f"{API}/oauth/token/", data=form, timeout=30,
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    d = r.json()
    if "access_token" not in d:
        raise RuntimeError(f"TikTok sign-in failed: {d}")
    return d


def _save(d):
    d["expires_at"] = time.time() + int(d.get("expires_in", 86400)) - 300
    TOKEN.write_text(json.dumps(d))


def _access(cfg):
    if not TOKEN.exists():
        raise RuntimeError("TikTok isn't signed in. Run: python -m clipper auth tiktok")
    d = json.loads(TOKEN.read_text())
    if time.time() > d.get("expires_at", 0):  # TikTok tokens last a day; refresh quietly
        d = _token({"client_key": cfg["client_key"], "client_secret": cfg["client_secret"],
                    "grant_type": "refresh_token", "refresh_token": d["refresh_token"]})
        _save(d)
    return d["access_token"]


def _post(path, token, body):
    r = requests.post(f"{API}{path}", json=body, timeout=60, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"})
    d = r.json()
    if d.get("error", {}).get("code", "ok") != "ok":
        raise RuntimeError(f"TikTok said: {d['error']}")
    return d.get("data", {})


def upload(video: Path, title, cfg):
    token = _access(cfg)
    size = video.stat().st_size
    chunk = size if size <= 64 * 2**20 else 10 * 2**20
    count = max(1, size // chunk)
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}
    if cfg.get("mode") == "inbox":
        data = _post("/post/publish/inbox/video/init/", token, {"source_info": source})
    else:
        opts = _post("/post/publish/creator_info/query/", token, {}).get("privacy_level_options", [])
        privacy = "PUBLIC_TO_EVERYONE" if "PUBLIC_TO_EVERYONE" in opts else (opts or ["SELF_ONLY"])[0]
        data = _post("/post/publish/video/init/", token, {
            "post_info": {"title": title[:2200], "privacy_level": privacy, "disable_comment": False,
                          "disable_duet": False, "disable_stitch": False},
            "source_info": source})
    with open(video, "rb") as fh:
        for i in range(count):
            start = i * chunk
            end = size - 1 if i == count - 1 else start + chunk - 1  # last piece takes the remainder
            fh.seek(start)
            body = fh.read(end - start + 1)
            r = requests.put(data["upload_url"], data=body, timeout=600, headers={
                "Content-Type": "video/mp4", "Content-Length": str(len(body)),
                "Content-Range": f"bytes {start}-{end}/{size}"})
            r.raise_for_status()
    pid = data["publish_id"]
    for _ in range(60):
        s = _post("/post/publish/status/fetch/", token, {"publish_id": pid})
        st = s.get("status")
        if st in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX"):
            return "TikTok: posted" if st == "PUBLISH_COMPLETE" else "TikTok: sent to your drafts"
        if st == "FAILED":
            raise RuntimeError(f"TikTok publishing failed: {s.get('fail_reason')}")
        time.sleep(5)
    return f"TikTok: still processing ({pid})"
