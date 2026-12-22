"""Posts Reels through Instagram's official API (Instagram Login, own account)."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

HOST = "https://graph.instagram.com"
VERSION = os.environ.get("INSTAGRAM_API_VERSION", "v25.0")
METRICS = ("views", "reach", "likes", "comments", "shares", "saved")


class InstagramError(Exception):
    """Instagram said no. `uncertain` means the request may still have gone through."""

    def __init__(self, msg, uncertain=False):
        super().__init__(msg)
        self.uncertain = uncertain


class Instagram:
    def __init__(self, env_file: Path, token_file: Path, session=None, sleep=time.sleep):
        self.env_file, self.token_file = env_file, token_file
        self.http, self.sleep = session or requests.Session(), sleep

    # ---- token ----
    def _env_token(self) -> str:
        if self.env_file.exists():
            for line in self.env_file.read_text(encoding="utf-8-sig").splitlines():
                k, _, v = line.partition("=")
                if k.strip() == "INSTAGRAM_TOKEN":
                    return v.strip().strip("\"'")
        return os.environ.get("INSTAGRAM_TOKEN", "")

    def _saved(self) -> dict:
        try:
            return json.loads(self.token_file.read_text())
        except (OSError, ValueError):
            return {}

    def token(self) -> str:
        env, saved = self._env_token(), self._saved()
        # A refreshed copy counts only while .env still holds the token it came from.
        return saved["token"] if env and saved.get("source") == env else env

    def _save_token(self, token: str) -> None:
        fd = os.open(self.token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"source": self._env_token(), "token": token, "at": time.time()}, f)

    def refresh_if_due(self) -> None:
        """Tokens last 60 days; renew weekly so posting doesn't silently stop."""
        token, saved = self.token(), self._saved()
        if not token:
            return
        if saved.get("source") != self._env_token():
            self._save_token(token)  # start the clock; Instagram won't refresh a day-old token
        elif time.time() - saved["at"] > 7 * 86400:
            r = self._call("GET", f"{HOST}/refresh_access_token", auth=False,
                           params={"grant_type": "ig_refresh_token", "access_token": token})
            self._save_token(r["access_token"])

    # ---- requests ----
    def _call(self, method, url, auth=True, **kw) -> dict:
        headers = kw.pop("headers", {})
        if auth:
            headers = {"Authorization": f"Bearer {self.token()}", **headers}
        try:
            r = self.http.request(method, url, headers=headers, timeout=kw.pop("timeout", 60), **kw)
        except requests.RequestException as e:
            # Never include the exception text: it can contain the token in a URL.
            raise InstagramError(f"Couldn't reach Instagram ({type(e).__name__}).", uncertain=True) from None
        try:
            body = r.json()
        except ValueError:
            body = {}
        if not r.ok or not isinstance(body, dict) or "error" in body:
            err = body.get("error") if isinstance(body, dict) else None
            msg = err.get("error_user_msg") or err.get("message") if isinstance(err, dict) else None
            raise InstagramError(msg or f"Instagram returned an error (HTTP {r.status_code}).",
                                 uncertain=r.status_code >= 500)
        return body

    def account(self) -> dict:
        return self._call("GET", f"{HOST}/{VERSION}/me", params={"fields": "user_id,username"})

    # ---- posting ----
    def upload(self, video: Path, caption: str) -> str:
        """Upload a Reel and wait until Instagram has processed it. Nothing is public yet."""
        uid = self.account()["user_id"]
        c = self._call("POST", f"{HOST}/{VERSION}/{uid}/media", json={
            "media_type": "REELS", "upload_type": "resumable", "caption": caption,
            "share_to_feed": True, "is_ai_generated": True})
        uri = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{VERSION}/{c['id']}"
        host = urlparse(uri)
        if host.scheme != "https" or host.hostname != "rupload.facebook.com":
            raise InstagramError("Instagram returned an unexpected upload address.")
        with video.open("rb") as f:
            self._call("POST", uri, data=f, timeout=600, headers={
                "Authorization": f"OAuth {self.token()}", "offset": "0",
                "file_size": str(video.stat().st_size)})
        for _ in range(60):
            status = self.container_status(c["id"])
            if status == "FINISHED":
                return c["id"]
            if status in ("ERROR", "EXPIRED"):
                raise InstagramError("Instagram couldn't process this video.")
            self.sleep(10)
        raise InstagramError("Instagram is taking too long to process this video.")

    def container_status(self, cid: str) -> str:
        return self._call("GET", f"{HOST}/{VERSION}/{cid}", params={"fields": "status_code"})["status_code"]

    def publish(self, cid: str) -> str:
        uid = self.account()["user_id"]
        return self._call("POST", f"{HOST}/{VERSION}/{uid}/media_publish", json={"creation_id": cid})["id"]

    def metrics(self, media_id: str) -> dict:
        data = self._call("GET", f"{HOST}/{VERSION}/{media_id}/insights",
                          params={"metric": ",".join(METRICS)})["data"]
        return {m["name"]: m["values"][0]["value"] for m in data if m.get("values")}
