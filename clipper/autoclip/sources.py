"""Live status, video address and chat for Kick and Twitch. No login needed for either."""
from __future__ import annotations

import asyncio
import json
import random
import re
import uuid
from dataclasses import dataclass, field

import requests
import websockets

UA = {"User-Agent": "Mozilla/5.0"}
KICK_REALTIME = "https://web.kick.com/api/v1/realtime"
EMOTE = re.compile(r"\[emote:\d+:([^\]]*)\]")


@dataclass
class Live:
    url: str
    title: str = ""
    tags: list[str] = field(default_factory=list)
    chat_id: int = 0
    channel_id: int = 0


def kick_live(name: str) -> Live | None:
    r = requests.get(f"https://kick.com/api/v2/channels/{name}", headers=UA, timeout=20)
    r.raise_for_status()
    d = r.json()
    s = d.get("livestream")
    if not s or not d.get("playback_url"):
        return None
    return Live(d["playback_url"], s.get("session_title") or "",
                [c.get("slug", "") for c in s.get("categories") or []], d["chatroom"]["id"], d["id"])


def twitch_live(name: str) -> Live | None:
    from streamlink import Streamlink
    from streamlink.exceptions import NoStreamsError
    session = Streamlink()
    _, cls, url = session.resolve_url(f"https://www.twitch.tv/{name}")
    plugin = cls(session, url)
    try:
        streams = plugin.streams()
    except NoStreamsError:
        return None
    if "best" not in streams:
        return None
    return Live(streams["best"].url, plugin.get_title() or "", [plugin.get_category() or ""])


def get_live(site: str, name: str) -> Live | None:
    return {"kick": kick_live, "twitch": twitch_live}[site](name)


# ---------- chat: each generator yields (user, text) until the connection drops ----------
def _post(path: str, body: dict) -> dict:
    r = requests.post(f"{KICK_REALTIME}/{path}", json=body, headers=UA, timeout=20)
    r.raise_for_status()
    return r.json()["data"]


def kick_message(data: dict) -> tuple[str, str] | None:
    """Turn one chat event into (user, text). Emotes become their names."""
    if data.get("event") != "App\\Events\\ChatMessageEvent":
        return None
    msg = data["data"]
    msg = json.loads(msg) if isinstance(msg, str) else msg
    return msg["sender"]["username"], EMOTE.sub(r" \1 ", msg.get("content") or "").strip()


async def kick_chat(live: Live):
    client = str(uuid.uuid4())
    # Kick tells viewers which chat server to use; it has changed provider before.
    info = await asyncio.to_thread(_post, f"channels/{live.channel_id}/chat/connection", {
        "client": {"id": client, "type": "web"},
        "capabilities": {"accepted_providers": [{"provider": "pusher"}, {"provider": "centrifugo"}]}})
    conn = info["connections"][0]
    cred, room = conn["credentials"], f"chatrooms.{live.chat_id}.v2"
    if conn["provider"] == "pusher":
        url = (f"wss://ws-{cred['cluster']}.pusher.com/app/{cred['app_key']}"
               "?protocol=7&client=js&version=8.4.0&flash=false")
        async with websockets.connect(url) as ws:
            await ws.send(json.dumps({"event": "pusher:subscribe", "data": {"auth": "", "channel": room}}))
            async for raw in ws:
                e = json.loads(raw)
                if e["event"] == "pusher:ping":
                    await ws.send('{"event":"pusher:pong","data":{}}')
                elif m := kick_message(e):
                    yield m
        return
    token = (await asyncio.to_thread(_post, "auth/connection", {"client_id": client}))["token"]
    async with websockets.connect(cred["url"], origin="https://kick.com") as ws:
        await ws.send(json.dumps({"id": 1, "connect": {"token": token, "name": "js"}}))
        await ws.send(json.dumps({"id": 2, "subscribe": {"channel": room}}))
        while True:
            # The server pings every 25 seconds, so a long silence means a dead connection.
            for line in (await asyncio.wait_for(ws.recv(), 60)).splitlines():
                e = json.loads(line)
                if not e:
                    await ws.send("{}")
                elif e.get("error"):
                    raise ConnectionError(f"Kick chat refused the connection: {e['error']}")
                elif m := kick_message(e.get("push", {}).get("pub", {}).get("data") or {}):
                    yield m


def twitch_message(line: str) -> tuple[str, str] | None:
    m = re.match(r":(\w+)!\S+ PRIVMSG #\w+ :(.*)", line)
    return (m[1], m[2]) if m else None


async def twitch_chat(name: str):
    async with websockets.connect("wss://irc-ws.chat.twitch.tv:443") as ws:
        await ws.send(f"NICK justinfan{random.randint(10000, 99999)}")  # Twitch's read-only guest login
        await ws.send(f"JOIN #{name.lower()}")
        async for raw in ws:
            for line in raw.split("\r\n"):
                if line.startswith("PING"):
                    await ws.send("PONG" + line[4:])
                elif m := twitch_message(line):
                    yield m


def chat(site: str, name: str, live: Live):
    return kick_chat(live) if site == "kick" else twitch_chat(name)
