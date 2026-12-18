"""Kick: is a channel live, where its video is, and its live chat."""
import asyncio
import json

from curl_cffi import requests

# Kick's public chat runs on Pusher with this app key (the one kick.com itself uses).
PUSHER = "wss://ws-us2.pusher.com/app/32cbd69e4b950bf97679?protocol=7&client=js&version=8.4.0&flash=false"


def channel_info(slug):
    """Returns {'live', 'title', 'playback_url', 'chatroom_id', 'name'}."""
    # Kick sits behind Cloudflare, so look like a normal Chrome browser.
    r = requests.get(f"https://kick.com/api/v2/channels/{slug}", impersonate="chrome", timeout=20)
    r.raise_for_status()
    d = r.json()
    live = d.get("livestream") or None
    return {
        "live": bool(live and live.get("is_live", True)),
        "title": (live or {}).get("session_title", ""),
        "playback_url": d.get("playback_url"),
        "chatroom_id": (d.get("chatroom") or {}).get("id"),
        "name": (d.get("user") or {}).get("username", slug),
    }


async def chat(chatroom_id, on_message, stop: asyncio.Event):
    """Calls on_message(text) for each chat message until stop is set. Reconnects on drops."""
    import websockets
    while not stop.is_set():
        try:
            async with websockets.connect(PUSHER, ping_interval=None, max_size=2**22) as ws:
                for ch in (f"chatrooms.{chatroom_id}.v2", f"chatroom_{chatroom_id}"):
                    await ws.send(json.dumps({"event": "pusher:subscribe",
                                              "data": {"auth": "", "channel": ch}}))
                while not stop.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=5)
                    except asyncio.TimeoutError:
                        continue
                    msg = json.loads(raw)
                    ev = msg.get("event", "")
                    if ev == "pusher:ping":
                        await ws.send(json.dumps({"event": "pusher:pong", "data": {}}))
                    elif ev.endswith("ChatMessageEvent"):
                        data = msg.get("data")
                        data = json.loads(data) if isinstance(data, str) else data or {}
                        on_message(data.get("content", ""))
        except Exception as e:  # network blips: wait and reconnect
            if not stop.is_set():
                print(f"  chat connection dropped ({e}); reconnecting")
                await asyncio.sleep(5)
