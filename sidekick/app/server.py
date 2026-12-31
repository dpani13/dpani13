"""Sidekick's local web server. Listens on this computer only."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from urllib.parse import quote

import anthropic
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .brain import Brain
from .chats import Chats

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
MAX_UPLOAD = 30 * 1024 * 1024


def load_env(path: Path) -> None:
    """Read KEY=value lines from .env without overriding what is already set."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#") and value.strip():
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_env(ENV_FILE)
client = anthropic.Anthropic()  # ANTHROPIC_API_KEY, or an `ant auth login` profile
brain = Brain(client, ROOT / "data" / "state.json")
chats = Chats(client, brain, budget_cents=round(float(os.environ.get("SIDEKICK_BUDGET_USD", "5")) * 100))
setup_lock = threading.Lock()
setup = {"ready": False, "error": "", "needs_key": False}

app = FastAPI(title="Sidekick")


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """Stop other websites open in your browser from talking to Sidekick."""
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and origin != f"http://{request.headers.get('host')}":
        return JSONResponse({"detail": "Blocked."}, 403)
    return await call_next(request)


app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


def explain(error: Exception) -> tuple[str, bool]:
    """Turn an API failure into a sentence for the page, and say whether a new key would fix it."""
    if isinstance(error, TypeError):  # the SDK found no key and no `ant auth login` sign-in
        return "Sidekick needs an Anthropic API key to think.", True
    if isinstance(error, anthropic.AuthenticationError):
        return "Anthropic didn't accept that API key.", True
    if isinstance(error, anthropic.PermissionDeniedError):
        return f"This key isn't allowed to do that: {error.message}", True
    if isinstance(error, anthropic.RateLimitError):
        return "Anthropic is rate-limiting this account. Wait a minute and try again.", False
    if isinstance(error, anthropic.APIStatusError):
        return f"Anthropic refused the request: {error.message}", False
    if isinstance(error, anthropic.APIConnectionError):
        return "Couldn't reach Anthropic. Check your internet connection.", False
    return str(error) or type(error).__name__, False


def api(call):
    """Run one call for the page; API failures become a readable 502 instead of a stack trace."""
    try:
        return call()
    except KeyError:
        raise HTTPException(404, "Not found.")
    except (TypeError, anthropic.APIError) as error:
        raise HTTPException(502, explain(error)[0])


def ensure_setup() -> dict:
    with setup_lock:
        if not setup["ready"]:
            try:
                brain.ensure()
                setup.update(ready=True, error="", needs_key=False)
            except (TypeError, anthropic.APIError) as error:
                message, needs_key = explain(error)
                setup.update(ready=False, error=message, needs_key=needs_key)
        return setup


@app.get("/api/state")
def state():
    return {**ensure_setup(), "web": brain.state["web"], "budget_usd": chats.budget_cents / 100,
            "chats": chats.list()}


@app.post("/api/key")
def save_key(body: dict = Body(...)):
    key = str(body.get("key", "")).strip()
    if not key or any(c.isspace() for c in key):
        raise HTTPException(400, "Paste the whole key, with no spaces.")
    kept = [line for line in (ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else [])
            if not line.startswith("ANTHROPIC_API_KEY=")]
    ENV_FILE.write_text("\n".join([f"ANTHROPIC_API_KEY={key}", *kept]) + "\n")
    os.environ["ANTHROPIC_API_KEY"] = key
    client.api_key = key
    return state()


@app.post("/api/settings")
def settings(body: dict = Body(...)):
    api(lambda: brain.set_web(bool(body.get("web"))))
    return state()


@app.post("/api/chats")
def new_chat():
    return api(chats.new)


@app.get("/api/chats/{chat_id}")
def view_chat(chat_id: str, sync: bool = False):
    return api(lambda: chats.view(chat_id, sync))


@app.post("/api/chats/{chat_id}/messages")
def send_message(chat_id: str, body: dict = Body(...)):
    text = str(body.get("text", "")).strip()
    if not text:
        raise HTTPException(400, "Type a message first.")
    api(lambda: chats.send(chat_id, text, [str(p) for p in body.get("attached", [])]))
    return {"ok": True}


@app.post("/api/chats/{chat_id}/decisions")
def decide(chat_id: str, body: dict = Body(...)):
    api(lambda: chats.decide(chat_id, str(body.get("id", "")), bool(body.get("allow"))))
    return {"ok": True}


@app.post("/api/chats/{chat_id}/stop")
def stop(chat_id: str):
    api(lambda: chats.stop(chat_id))
    return {"ok": True}


@app.post("/api/chats/{chat_id}/budget")
def raise_budget(chat_id: str):
    return {"limit_usd": api(lambda: chats.raise_budget(chat_id)) / 100}


@app.put("/api/chats/{chat_id}/files")
async def upload(chat_id: str, name: str, request: Request):
    data = await request.body()
    if not data or len(data) > MAX_UPLOAD:
        raise HTTPException(400, "Files must be between 1 byte and 30 MB.")
    return {"path": api(lambda: chats.upload(chat_id, name, data))}


@app.get("/api/chats/{chat_id}/files")
def list_files(chat_id: str):
    return api(lambda: chats.outputs(chat_id))


@app.get("/api/chats/{chat_id}/files/{file_id}")
def download(chat_id: str, file_id: str):
    name, data = api(lambda: chats.download(chat_id, file_id))
    safe = quote(name.replace("\\", "/").rsplit("/", 1)[-1] or "file")  # the name came from the cloud computer
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{safe}"})


@app.get("/")
def home():
    return FileResponse(ROOT / "app" / "web" / "index.html")


app.mount("/", StaticFiles(directory=ROOT / "app" / "web"), name="web")
