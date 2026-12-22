"""Renders shots with Google's Veo 3.1 Lite through fal.ai, a paid service.

Money rules: the cost is recorded before each request, a request that would pass the optional
monthly limit is refused, and accepted jobs are saved so a restart collects them instead of paying again.

WORLDLOOP_DEMO=1 draws free placeholder shots instead.
"""
from __future__ import annotations

import math
import os
import random
import subprocess
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import numpy as np
import requests

from . import envfile

DEMO = os.environ.get("WORLDLOOP_DEMO") == "1"
FPS = 24
SHOT_SECONDS = 4
MODEL = "fal-ai/veo3.1/lite"
# US dollars per second without audio, from fal.ai's model page in December 2026. Update if fal changes them.
PRICES = {"720p": 0.03, "1080p": 0.05}
SIZES = {"720p": (720, 1280), "1080p": (1080, 1920)}
FAL_HOSTS = {"queue.fal.run", "queue.falrun.com"}


class RenderError(Exception):
    pass


class Waiting(Exception):
    """Can't render yet (no key, or monthly limit reached). Not a failure."""


def shot_cost(quality: str) -> float:
    return round(PRICES[quality] * SHOT_SECONDS, 4)


class DemoRenderer:
    demo = True

    def ready(self, rid, count):
        pass

    def shot(self, rid, i, prompt, seed, on_progress):
        return _demo_shot(seed, on_progress)

    def cleanup(self, rid):
        pass


class CloudRenderer:
    demo = False

    def __init__(self, store, env_file: Path, work: Path, http=None, sleep=time.sleep):
        self.store, self.env_file, self.work = store, env_file, work
        self.http, self.sleep = http or requests.Session(), sleep
        work.mkdir(parents=True, exist_ok=True)

    def key(self) -> str:
        return envfile.read(self.env_file, "FAL_KEY")

    def _file(self, rid, i) -> Path:
        return self.work / f"{rid}-{i}.mp4"

    def ready(self, rid: int, count: int) -> None:
        """Raise Waiting unless the whole Reel can be paid for, so none is left half made."""
        if not self.key():
            raise Waiting("Add your fal.ai key to the .env file")
        unpaid = sum(not self._file(rid, i).exists() and not self.store.job(rid, i) for i in range(count))
        s = self.store.settings()
        limit = s["monthly_limit"]
        if limit is not None and self.store.spent() + unpaid * shot_cost(s["quality"]) > limit + 1e-9:
            raise Waiting("Monthly spending limit reached")

    # ---- fal.ai ----
    def _call(self, method, url, **kw):
        p = urlparse(url)
        if p.scheme != "https" or p.hostname not in FAL_HOSTS:
            raise RenderError("fal.ai returned an unexpected address.")  # never send the key elsewhere
        return self.http.request(method, url, timeout=60, allow_redirects=False,
                                 headers={"Authorization": f"Key {self.key()}"}, **kw)

    @staticmethod
    def _reason(r) -> str:
        if r.status_code == 401:
            return "fal.ai didn't accept your key."
        try:
            detail = r.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        if isinstance(detail, list) and detail and isinstance(detail[0], dict):
            detail = detail[0].get("msg")
        return f"fal.ai: {detail or f'error {r.status_code}'}"

    def _submit(self, rid, i, prompt) -> dict:
        s = self.store.settings()
        spend_id = self.store.reserve(shot_cost(s["quality"]), s["monthly_limit"])
        if spend_id is None:
            raise RenderError("Monthly spending limit reached.")
        try:
            r = self._call("POST", f"https://queue.fal.run/{MODEL}", json={
                "prompt": prompt, "aspect_ratio": "9:16", "duration": f"{SHOT_SECONDS}s",
                "resolution": s["quality"], "generate_audio": False})
        except requests.RequestException as e:
            # It may have been accepted, so the cost stays counted.
            raise RenderError(f"Lost connection to fal.ai ({type(e).__name__}).") from None
        if 400 <= r.status_code < 500:
            self.store.refund(spend_id)  # refused outright, so nothing was made
        if not r.ok:
            raise RenderError(self._reason(r))
        body = r.json()
        job = {"status_url": body["status_url"], "response_url": body["response_url"]}
        self.store.save_job(rid, i, job)
        return job

    def _wait(self, rid, i, job, on_progress) -> str:
        """Poll until done and return the video's address."""
        polls = 180  # 15 minutes
        for n in range(polls):
            try:
                r = self._call("GET", job["status_url"])
                if r.status_code < 400 and r.json().get("status") == "COMPLETED":
                    r = self._call("GET", job["response_url"])
                    if r.ok:
                        return r.json()["video"]["url"]
                    if r.status_code != 401:
                        self.store.drop_job(rid, i)  # this job failed for good; a retry starts a new one
                    raise RenderError(self._reason(r))
                if r.status_code in (401, 403, 404):
                    if r.status_code == 404:
                        self.store.drop_job(rid, i)
                    raise RenderError(self._reason(r))
            except requests.RequestException:
                pass  # brief dropout; the job carries on without us
            on_progress(min(.9, n / 24))
            self.sleep(5)
        raise RenderError("fal.ai is taking too long. Try again later; you won't pay twice.")

    def _download(self, url: str, dest: Path) -> None:
        if urlparse(url).scheme != "https":
            raise RenderError("fal.ai returned an unexpected address.")
        part = dest.with_suffix(".part")
        try:
            with self.http.request("GET", url, stream=True, timeout=120) as r:
                if not r.ok:
                    raise RenderError(f"Couldn't download the video (error {r.status_code}).")
                with part.open("wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
        except requests.RequestException as e:
            raise RenderError(f"Download interrupted ({type(e).__name__}). Try again; you won't pay twice.") from None
        part.replace(dest)

    def shot(self, rid: int, i: int, prompt: str, seed: int, on_progress: Callable[[float], None]) -> np.ndarray:
        dest = self._file(rid, i)
        if not dest.exists():
            job = self.store.job(rid, i) or self._submit(rid, i, prompt)
            self._download(self._wait(rid, i, job, on_progress), dest)
        return decode(dest, *SIZES[self.store.settings()["quality"]])

    def cleanup(self, rid: int) -> None:
        for p in self.work.glob(f"{rid}-*"):
            p.unlink(missing_ok=True)
        self.store.drop_job(rid)


def decode(path: Path, w: int, h: int) -> np.ndarray:
    """Read a video as uint8 frames (n, h, w, 3)."""
    import imageio_ffmpeg

    p = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(path),
                        "-vf", f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    n = len(p.stdout) // (w * h * 3)
    if p.returncode or n < 2 * FPS:
        raise RenderError("The downloaded video couldn't be read.")
    return np.frombuffer(p.stdout, np.uint8, n * w * h * 3).reshape(n, h, w, 3)


def _demo_shot(seed, on_progress, w=360, h=640, count=96):
    """Placeholder: layered dunes under a moving moon."""
    rng = random.Random(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    top = np.array([rng.randint(20, 90), rng.randint(20, 80), rng.randint(90, 170)], np.float32)
    low = np.array([rng.randint(180, 255), rng.randint(110, 190), rng.randint(130, 200)], np.float32)
    sky = top + (low - top) * (yy / h)[..., None]
    phases = [rng.random() * 6 for _ in range(4)]
    out = np.empty((count, h, w, 3), np.uint8)
    for i in range(count):
        t = i / count
        f = sky.copy()
        d = np.hypot(xx - w * (.35 + .3 * t), yy - h * .33)
        f += (np.clip(1 - (d - 68) / 3, 0, 1) * 90 + np.exp(-d / 104) * 60)[..., None]
        for k, ph in enumerate(phases):
            edge = h * (.58 + .1 * k) + 21 * np.sin(xx / (72 - 10 * k) + ph + t * (1 + k))
            f = np.where((yy > edge)[..., None], top * (.95 - .2 * k), f)
        out[i] = f.clip(0, 255)
        if i % 16 == 0:
            on_progress(t)
    return out


def quality_warning(frames: np.ndarray) -> str:
    """Catch obviously broken renders. It can't judge taste; that's what review is for."""
    small = frames[::6, ::8, ::8].astype(np.float32)
    motion = np.abs(np.diff(small, axis=0)).mean(axis=(1, 2, 3))
    if small.mean() < 14:
        return "Very dark"
    if small.std(axis=(1, 2, 3)).min() < 6:
        return "Contains a nearly blank frame"
    if motion.mean() < 0.4:
        return "Almost no movement"
    if math.isnan(motion.max()) or motion.max() > 70:
        return "Heavy flicker"
    return ""
