"""Instagram Reels upload through the official Instagram Graph API (Business or Creator account)."""
import time
from pathlib import Path

import requests


def upload(video: Path, caption, cfg):
    host, ver = cfg["graph_host"], cfg["api_version"]
    token, uid = cfg["access_token"], cfg["user_id"]
    if not (token and uid):
        raise RuntimeError("Instagram needs user_id and access_token in config.json (see CLIPPER.md)")
    r = requests.post(f"https://{host}/{ver}/{uid}/media", timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption[:2100],
        "share_to_feed": "true", "access_token": token})
    r.raise_for_status()
    cid = r.json()["id"]
    size = video.stat().st_size
    with open(video, "rb") as fh:
        r = requests.post(f"https://rupload.facebook.com/ig-api-upload/{ver}/{cid}", data=fh, timeout=600,
                          headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    r.raise_for_status()
    for _ in range(60):  # Instagram processes the video before it can be published
        s = requests.get(f"https://{host}/{ver}/{cid}", timeout=30,
                         params={"fields": "status_code,status", "access_token": token}).json()
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram couldn't process the video: {s.get('status')}")
        time.sleep(5)
    else:
        raise RuntimeError("Instagram took too long to process the video")
    r = requests.post(f"https://{host}/{ver}/{uid}/media_publish", timeout=60,
                      data={"creation_id": cid, "access_token": token})
    r.raise_for_status()
    mid = r.json()["id"]
    link = requests.get(f"https://{host}/{ver}/{mid}", timeout=30,
                        params={"fields": "permalink", "access_token": token}).json().get("permalink")
    return link or f"instagram media {mid}"
