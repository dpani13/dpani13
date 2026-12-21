"""Talking to Kick: channel info, the live video address and the live chat.

Chat comes from Kick's real-time websocket (Pusher). Kick changes the Pusher key
now and then, so we read the current one from Kick's own website on start-up.
If the websocket can't be reached, we fall back to reading the chat history
endpoint every second, which is slower but still catches hype spikes.
"""
import json
import re
import threading
import time
from pathlib import Path

from .util import http_get, log

API = "https://kick.com/api/v2/channels/{slug}"
HISTORY = "https://web.kick.com/api/v1/chat/{channel_id}/history"
DEFAULT_PUSHER = {"key": "32cbd69e4b950bf97679", "cluster": "us2", "host": None}
CHAT_EVENT = "App\\Events\\ChatMessageEvent"


def channel_info(slug):
    """Returns dict with id, chatroom_id, live, title, playback_url (or raises)."""
    r = http_get(API.format(slug=slug))
    if r.status_code == 404:
        raise ValueError(f"Kick channel '{slug}' not found")
    r.raise_for_status()
    d = r.json()
    ls = d.get("livestream") or {}
    return {
        "id": d["id"],
        "chatroom_id": d["chatroom"]["id"],
        "live": bool(ls.get("is_live")),
        "title": ls.get("session_title") or "",
        "playback_url": d.get("playback_url"),
    }


# ---------------------------------------------------------------- Pusher key lookup
_pusher_lock = threading.Lock()


def _discover_pusher():
    """Scan Kick's web-app scripts for the Pusher key, cluster and host."""
    html = http_get("https://kick.com/", accept="text/html").text
    urls = re.findall(r'(https://assets\.kick\.com/[^"\'\s]+?\.js|/_next/static/[^"\'\s]+?\.js)', html)
    seen, found = set(), []
    for u in urls:
        if u.startswith("/"):
            u = "https://kick.com" + u
        if u in seen:
            continue
        seen.add(u)
        if len(seen) > 120:
            break
        try:
            js = http_get(u, accept="*/*").text
        except Exception:
            continue
        if "pusher" not in js.lower() and "cluster" not in js:
            continue
        for m in re.finditer(r'["\']([0-9a-f]{20})["\']', js):
            ctx = js[max(0, m.start() - 400): m.end() + 400]
            if "cluster" not in ctx and "usher" not in ctx and "wsHost" not in ctx:
                continue
            cl = re.search(r'cluster\s*:\s*["\']([a-z0-9-]+)["\']', ctx)
            host = re.search(r'wsHost\s*:\s*["\']([a-z0-9.-]+)["\']', ctx)
            found.append({"key": m.group(1), "cluster": cl.group(1) if cl else "us2",
                          "host": host.group(1) if host else None})
    return found


def pusher_candidates(data_dir, override=None):
    """Settings to try in order: your config, last working, discovered, built-in."""
    cache = Path(data_dir) / "pusher.json"
    cands = []
    if override and override.get("key"):
        cands.append(override)
    with _pusher_lock:
        if cache.exists():
            try:
                cands.append(json.loads(cache.read_text()))
            except Exception:
                pass
        try:
            cands += _discover_pusher()
        except Exception as e:
            log("chat", f"couldn't read Kick's chat settings from its website ({e})")
    cands.append(DEFAULT_PUSHER)
    out, keys = [], set()
    for c in cands:
        k = (c["key"], c.get("cluster"), c.get("host"))
        if k not in keys:
            keys.add(k)
            out.append(c)
    return out


def _ws_url(c):
    host = c.get("host") or f"ws-{c.get('cluster') or 'us2'}.pusher.com"
    return f"wss://{host}/app/{c['key']}?protocol=7&client=js&version=8.4.0&flash=false"


# ---------------------------------------------------------------- chat client
class ChatClient(threading.Thread):
    """Calls on_message(text) for every chat message, via websocket or polling."""

    def __init__(self, tag, channel_id, chatroom_id, on_message, data_dir, pusher_override=None):
        super().__init__(daemon=True)
        self.tag, self.channel_id, self.chatroom_id = tag, channel_id, chatroom_id
        self.on_message, self.data_dir = on_message, data_dir
        self.pusher_override = pusher_override
        self.stop_event = threading.Event()
        self.mode = "starting"

    def stop(self):
        self.stop_event.set()

    def run(self):
        while not self.stop_event.is_set():
            if not self._run_websocket():
                self._run_polling(duration=600)  # retry the websocket every 10 min

    # -- websocket ---------------------------------------------------------
    def _run_websocket(self):
        import websocket  # websocket-client

        for c in pusher_candidates(self.data_dir, self.pusher_override):
            if self.stop_event.is_set():
                return True
            try:
                ws = websocket.create_connection(
                    _ws_url(c), timeout=10,
                    header=["Origin: https://kick.com", "User-Agent: Mozilla/5.0"])
                first = json.loads(ws.recv())
            except Exception as e:
                log(self.tag, f"chat websocket failed ({str(e).splitlines()[0][:80]})")
                continue
            if first.get("event") != "pusher:connection_established":
                ws.close()
                continue
            ws.send(json.dumps({"event": "pusher:subscribe",
                                "data": {"auth": "", "channel": f"chatrooms.{self.chatroom_id}.v2"}}))
            log(self.tag, "chat connected (live websocket)")
            self.mode = "websocket"
            (Path(self.data_dir) / "pusher.json").write_text(json.dumps(c))
            return self._read_websocket(ws)
        log(self.tag, "chat websocket unavailable, reading chat by polling instead")
        return False

    def _read_websocket(self, ws):
        ws.settimeout(30)
        last_msg = time.time()
        while not self.stop_event.is_set():
            try:
                raw = ws.recv()
            except Exception:
                # Idle 30 s: ping to keep it alive. No chat at all for 2 min on a
                # live stream usually means the subscription silently broke.
                if time.time() - last_msg > 120:
                    log(self.tag, "no chat for 2 minutes, reconnecting")
                    ws.close()
                    return False
                try:
                    ws.send(json.dumps({"event": "pusher:ping", "data": {}}))
                    continue
                except Exception:
                    return False
            if not raw:
                return False
            m = json.loads(raw)
            ev = m.get("event")
            if ev == CHAT_EVENT:
                last_msg = time.time()
                try:
                    self.on_message(json.loads(m["data"]).get("content", ""), 1.0)
                except Exception:
                    pass
            elif ev == "pusher:ping":
                ws.send(json.dumps({"event": "pusher:pong", "data": {}}))
        ws.close()
        return True

    # -- polling fallback -------------------------------------------------
    def _run_polling(self, duration):
        self.mode = "polling"
        seen = {}
        last_poll = time.time() - 1.0
        end = time.time() + duration
        url = HISTORY.format(channel_id=self.channel_id)
        while time.time() < end and not self.stop_event.is_set():
            t0 = time.time()
            try:
                msgs = http_get(url).json()["data"]["messages"]
            except Exception:
                msgs = []
            new = [m for m in msgs if m["id"] not in seen]
            for m in new:
                seen[m["id"]] = t0
            # The endpoint returns only the last 25 messages. When chat is busy
            # all 25 are new and we're missing some, so weight each one by how
            # many we probably missed (from the time span the 25 cover).
            weight = 1.0
            if msgs and len(new) == len(msgs):
                ts = sorted(m["created_at"] for m in msgs)
                span = max(1.0, _iso_seconds(ts[-1]) - _iso_seconds(ts[0]) + 1)
                weight = max(1.0, (len(msgs) / span) * min(5.0, t0 - last_poll) / len(new))
            last_poll = t0
            for m in new:
                self.on_message(m.get("content", ""), weight)
            if len(seen) > 5000:
                seen = {k: v for k, v in seen.items() if t0 - v < 60}
            self.stop_event.wait(max(0.0, 1.0 - (time.time() - t0)))


def _iso_seconds(s):
    import datetime as dt
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def best_variant(master_url, max_height=1080):
    """Pick the highest-quality video variant at or below max_height."""
    try:
        text = http_get(master_url, accept="*/*").text
    except Exception:
        return master_url
    if "#EXT-X-STREAM-INF" not in text:
        return master_url
    lines = text.splitlines()
    best, best_key = None, (-1, -1)
    for i, line in enumerate(lines):
        if not line.startswith("#EXT-X-STREAM-INF"):
            continue
        uri = next((l for l in lines[i + 1:] if l and not l.startswith("#")), None)
        if not uri:
            continue
        res = re.search(r"RESOLUTION=\d+x(\d+)", line)
        bw = re.search(r"BANDWIDTH=(\d+)", line)
        h = int(res.group(1)) if res else 0
        if h > max_height:
            continue
        key = (h, int(bw.group(1)) if bw else 0)
        if key > best_key:
            best_key, best = key, uri
    if not best:
        return master_url
    if best.startswith("http"):
        return best
    from urllib.parse import urljoin
    return urljoin(master_url, best)
