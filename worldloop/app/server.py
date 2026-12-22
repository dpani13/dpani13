"""Worldloop's local web server. Listens on this computer only."""
from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .autopilot import Autopilot
from .instagram import Instagram, InstagramError
from .learn import weights
from .local import LocalRenderer
from .render import DEMO, CloudRenderer, DemoRenderer, shot_cost
from .store import Store

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ("data-demo" if DEMO else "data")  # placeholders never mix with real Reels
REELS = DATA / "reels"
REELS.mkdir(parents=True, exist_ok=True)
store = Store(DATA / "worldloop.db")
ig = Instagram(ROOT / ".env", DATA / "token.json")
CLOUD = os.environ.get("WORLDLOOP_ENGINE") == "cloud"  # paid; off unless asked for
renderer = (DemoRenderer() if DEMO else CloudRenderer(store, ROOT / ".env", DATA / "shots") if CLOUD
            else LocalRenderer(store))
pilot = Autopilot(store, ig, renderer, REELS)


@asynccontextmanager
async def lifespan(_app):
    pilot.start()
    yield


app = FastAPI(title="Worldloop", lifespan=lifespan)


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """Stop other websites open in your browser from pressing Worldloop's buttons."""
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and origin != f"http://{request.headers.get('host')}":
        return JSONResponse({"detail": "Blocked."}, 403)
    return await call_next(request)


app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.get("/api/state")
def state():
    s = store.settings()
    return {"reels": store.list(limit=60), "settings": s, "demo": renderer.demo, "spent": store.spent(),
            "reel_cost": round(3 * shot_cost(s["quality"]), 2), "paid": CLOUD and not DEMO, "has_key": CLOUD and not DEMO and bool(renderer.key()),
            "connected": bool(ig.token()), "make_error": store.kv_get("make_error", ""),
            "post_error": store.kv_get("post_error", ""),
            "weights": weights(store.list("posted"), time.time())}


@app.post("/api/settings")
def settings(new: dict = Body(...)):
    try:
        s = store.save_settings(new)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if new.get("make_enabled"):
        store.kv_set("make_error", "")
        store.kv_set("make_since", max((r["id"] for r in store.list(limit=1)), default=0))
    return s


@app.post("/api/test-connection")
def test_connection():
    if not ig.token():
        raise HTTPException(400, "Add your token to the .env file first.")
    try:
        name = ig.account().get("username")
    except InstagramError as e:
        raise HTTPException(400, str(e))
    store.kv_set("post_error", "")
    return {"username": name}


@app.post("/api/reels")
def make_one():
    return {"id": pilot.add_idea()}


# action: (statuses it's allowed from, changes)
ACTIONS = {
    "approve": (("review", "rejected"), {"status": "approved", "message": ""}),
    "reject": (("queued", "review", "approved", "failed"), {"status": "rejected", "post_now": 0}),
    "retry": (("failed",), {"status": "queued", "message": "Waiting to render"}),
    "post": (("approved",), {"post_now": 1, "message": "Posting next"}),
    "was-posted": (("check",), {"status": "posted", "message": ""}),
    "not-posted": (("check",), {"status": "approved", "message": ""}),
}


@app.post("/api/reels/{rid}/caption")
def caption(rid: int, body: dict = Body(...)):
    text = body.get("caption")
    if not isinstance(text, str) or len(text) > 2200:
        raise HTTPException(400, "Captions can be up to 2,200 characters.")
    if not store.update(rid, only_if=("review", "approved"), caption=text):
        raise HTTPException(409, "This Reel can't be edited now.")
    return {"ok": True}


@app.post("/api/reels/{rid}/{action}")
def act(rid: int, action: str):
    if action not in ACTIONS:
        raise HTTPException(404, "Unknown action.")
    if action == "post" and (pilot.renderer.demo or not ig.token()):
        raise HTTPException(400, "Demo clips can't be posted." if pilot.renderer.demo
                            else "Connect Instagram first.")
    allowed, changes = ACTIONS[action]
    if action in ("approve", "was-posted") and store.get(rid) and not pilot.video(rid).exists():
        raise HTTPException(409, "The video file is missing.")
    if action == "was-posted":
        changes = {**changes, "posted_at": time.time()}
    if not store.update(rid, only_if=allowed, **changes):
        raise HTTPException(409, "That's no longer possible for this Reel.")
    return {"ok": True}


@app.get("/video/{rid}")
def video(rid: int):
    p = pilot.video(rid)
    if not p.exists():
        raise HTTPException(404, "No video.")
    return FileResponse(p, media_type="video/mp4", filename=f"worldloop-{rid}.mp4",
                        content_disposition_type="inline")


app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
