"""Takes requests for clips and renders them one at a time in the background."""
from __future__ import annotations

import random
import threading
import time
from pathlib import Path
from typing import Optional

from PIL import Image

from .moves import FRAMES, FORMAT, LOOK, MOVE, SPEED, build_prompt, size
from .render import Renderer, fit, write_mp4
from .store import Store


class Studio:
    def __init__(self, store: Store, renderer: Renderer, folder: Path):
        self.store, self.renderer, self.folder = store, renderer, folder
        folder.mkdir(parents=True, exist_ok=True)
        self.wake = threading.Event()

    def video(self, cid: int) -> Path: return self.folder / f"{cid}.mp4"
    def thumb(self, cid: int) -> Path: return self.folder / f"{cid}.jpg"
    def source(self, cid: int) -> Path: return self.folder / f"{cid}.src.jpg"

    def request(self, subject: str, move: str, look: str, fmt: str, seconds: int, speed: str = "fast",
                image: Optional[Image.Image] = None, source_of: Optional[int] = None) -> int:
        """Queue a clip. Raises ValueError with a message meant for the person."""
        subject = " ".join(str(subject or "").split())
        if move not in MOVE or look not in LOOK or fmt not in FORMAT or seconds not in FRAMES \
                or speed not in SPEED:
            raise ValueError("Pick a camera move, look, shape, length and speed from the lists.")
        if len(subject) > 600:
            raise ValueError("Keep the description under 600 characters.")
        if image is None and source_of is not None and self.source(source_of).exists():
            image = Image.open(self.source(source_of))
            image.load()
        if not subject and image is None:
            raise ValueError("Describe the shot or add a picture to start from.")
        cid = self.store.add(subject=subject, move=move, look=look, fmt=fmt, seconds=seconds, speed=speed,
                             seed=random.randrange(2 ** 31), has_image=int(image is not None),
                             message="Waiting to render")
        if image is not None:
            image.convert("RGB").save(self.source(cid), quality=92)
        self.wake.set()
        return cid

    def delete(self, cid: int) -> bool:
        ok = self.store.delete(cid)
        for p in (self.video(cid), self.thumb(cid), self.source(cid)):
            p.unlink(missing_ok=True)
        return ok

    def render_next(self) -> bool:
        """Render the oldest waiting clip. False when nothing is waiting."""
        c = self.store.next_queued()
        if not c:
            return False
        cid = c["id"]
        began = time.time()
        self.store.update(cid, status="rendering", progress=0, message="Rendering", started=began)
        try:
            w, h = size(c["fmt"], c["speed"])
            image = None
            if c["has_image"] and self.source(cid).exists():
                image = Image.open(self.source(cid))
                image.load()
            frames = self.renderer.clip(
                build_prompt(c["subject"], c["move"], c["look"]), c["move"], c["seed"],
                w, h, FRAMES[c["seconds"]], SPEED[c["speed"]]["steps"], image,
                lambda p: self.store.update(cid, progress=round(min(p, 1) * 0.9, 3)))
            if not self.store.get(cid):  # deleted while it rendered
                return True
            self.store.update(cid, progress=0.93, message="Saving")
            write_mp4(frames, self.video(cid))
            Image.fromarray(frames[len(frames) // 3]).save(self.thumb(cid), quality=85)
            if not self.store.update(cid, status="done", progress=1, message="",
                                     took=round(time.time() - began, 1)):
                self.delete(cid)
        except Exception as e:  # show the person what went wrong and keep the queue moving
            self.store.update(cid, status="failed", message=str(e)[:300] or "Rendering failed.")
        return True

    def _loop(self):
        self.renderer.warm()
        while True:
            if not self.render_next():
                self.wake.wait(5)
                self.wake.clear()

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()
