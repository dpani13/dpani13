"""Rigshot's local web server. Listens on this computer only."""
from __future__ import annotations

import base64
import binascii
import io
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .moves import public
from .render import DEMO, Renderer
from .store import Store
from .studio import Studio

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ("data-demo" if DEMO else "data")  # demo clips never mix with real ones
DATA.mkdir(parents=True, exist_ok=True)
studio = Studio(Store(DATA / "rigshot.db"), Renderer(), DATA / "clips")
MAX_PICTURE = 12 * 1024 * 1024


@asynccontextmanager
async def lifespan(_app):
    studio.start()
    yield


app = FastAPI(title="Rigshot", lifespan=lifespan)


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """Stop other websites open in your browser from pressing Rigshot's buttons."""
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and origin != f"http://{request.headers.get('host')}":
        return JSONResponse({"detail": "Blocked."}, 403)
    return await call_next(request)


app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


def _picture(data_url):
    """Decode the picture the page sent, or explain why it can't be used."""
    if not data_url:
        return None
    if not isinstance(data_url, str) or not data_url.startswith("data:image/") or "," not in data_url:
        raise HTTPException(400, "That file isn't a picture Rigshot can read. Use a JPEG or PNG.")
    try:
        raw = base64.b64decode(data_url.split(",", 1)[1], validate=True)
        if len(raw) > MAX_PICTURE:
            raise HTTPException(400, "That picture is too large. Use one under 12 MB.")
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (binascii.Error, OSError, ValueError):
        raise HTTPException(400, "That file isn't a picture Rigshot can read. Use a JPEG or PNG.")
    return img


@app.get("/api/state")
def state():
    return {**public(), "demo": studio.renderer.demo, "clips": studio.store.list()}


@app.get("/api/clips")
def clips():
    return {"clips": studio.store.list()}


@app.post("/api/clips")
def make(body: dict = Body(...)):
    try:
        seconds = int(body.get("seconds", 4))
        again = body.get("picture_from")
        cid = studio.request(body.get("subject", ""), body.get("move"), body.get("look", "none"),
                             body.get("fmt"), seconds, body.get("speed", "fast"),
                             _picture(body.get("picture")),
                             int(again) if again is not None else None)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e) if isinstance(e, ValueError) and str(e)[:5] != "inval"
                            else "Those settings aren't valid.")
    return {"id": cid}


@app.post("/api/clips/{cid}/delete")
def delete(cid: int):
    if not studio.delete(cid):
        raise HTTPException(404, "That clip is already gone.")
    return {"ok": True}


def _file(path: Path, kind: str, name: str):
    if not path.exists():
        raise HTTPException(404, "Not found.")
    return FileResponse(path, media_type=kind, filename=name, content_disposition_type="inline")


@app.get("/video/{cid}")
def video(cid: int):
    return _file(studio.video(cid), "video/mp4", f"rigshot-{cid}.mp4")


@app.get("/thumb/{cid}")
def thumb(cid: int):
    return _file(studio.thumb(cid), "image/jpeg", f"rigshot-{cid}.jpg")


@app.get("/source/{cid}")
def source(cid: int):
    return _file(studio.source(cid), "image/jpeg", f"rigshot-{cid}-start.jpg")


app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
