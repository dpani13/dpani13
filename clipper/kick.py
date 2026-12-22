"""Kick: is a channel live, where its video is, and its live chat."""
import asyncio
import json
import uuid

from curl_cffi import requests

WEB = "https://web.kick.com/api/v1/realtime"


def channel_info(slug):
    """Returns {'live', 'title', 'playback_url', 'channel_id', 'chatroom_id', 'name'}."""
    # Kick sits behind Cloudflare, so look like a normal Chrome browser.
    r = requests.get(f"https://kick.com/api/v2/channels/{slug}", impersonate="chrome", timeout=20)
    r.raise_for_status()
    d = r.json()
    live = d.get("livestream") or None
    return {
        "live": bool(live and live.get("is_live", True)),
        "title": (live or {}).get("session_title", ""),
        "playback_url": d.get("playback_url"),
        "channel_id": d.get("id"),
        "chatroom_id": (d.get("chatroom") or {}).get("id"),
        "name": (d.get("user") or {}).get("username", slug),
    }


def _chat_server(channel_id):
    """Asks Kick which chat server to use, the same way kick.com does."""
    client = str(uuid.uuid4())
    r = requests.post(f"{WEB}/channels/{channel_id}/chat/connection", impersonate="chrome", timeout=20,
                      json={"client": {"id": client, "type": "web"}, "capabilities": {"accepted_providers": [
                          {"provider": "pusher"}, {"provider": "centrifugo"}]}})
    r.raise_for_status()
    for c in r.json()["data"]["connections"]:
        cred = c.get("credentials") or {}
        if c.get("provider") == "centrifugo" and cred.get("url"):
            t = requests.post(f"{WEB}/auth/connection", impersonate="chrome", timeout=20, json={"client_id": client})
            t.raise_for_status()
            return {"provider": "centrifugo", "url": cred["url"], "token": t.json()["data"]["token"]}
        if c.get("provider") == "pusher" and cred.get("app_key"):
            return {"provider": "pusher", "url": f"wss://ws-{cred['cluster']}.pusher.com/app/{cred['app_key']}"
                                                 "?protocol=7&client=js&version=8.5.0&flash=false"}
    raise RuntimeError("Kick offered no chat server this program understands")


def _message_text(payload):
    """Pulls the chat text out of a Kick chat event, or None if it isn't a chat message."""
    if not isinstance(payload, dict) or not str(payload.get("event", "")).endswith("ChatMessageEvent"):
        return None
    data = payload.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return None
    return (data or {}).get("content", "")


async def chat(channel_id, chatroom_id, on_message, stop: asyncio.Event):
    """Calls on_message(text) for each chat message until stop is set. Reconnects on drops."""
    import websockets
    room = f"chatrooms.{chatroom_id}.v2"
    while not stop.is_set():
        try:
            server = await asyncio.to_thread(_chat_server, channel_id)
            async with websockets.connect(server["url"], ping_interval=None, max_size=2**22,
                                          origin="https://kick.com") as ws:
                if server["provider"] == "centrifugo":
                    await ws.send(json.dumps({"id": 1, "connect": {"token": server["token"], "name": "js"}}))
                    await ws.send(json.dumps({"id": 2, "subscribe": {"channel": room}}))
                else:
                    await ws.send(json.dumps({"event": "pusher:subscribe", "data": {"auth": "", "channel": room}}))
                while not stop.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=5)
                    except asyncio.TimeoutError:
                        continue
                    for line in raw.splitlines():  # Centrifugo can send several messages at once
                        if not line.strip():
                            continue
                        msg = json.loads(line)
                        if server["provider"] == "centrifugo":
                            if msg == {}:  # server ping
                                await ws.send("{}")
                            elif msg.get("error"):
                                raise RuntimeError(msg["error"])
                            else:
                                text = _message_text(((msg.get("push") or {}).get("pub") or {}).get("data"))
                                if text is not None:
                                    on_message(text)
                        elif msg.get("event") == "pusher:ping":
                            await ws.send(json.dumps({"event": "pusher:pong", "data": {}}))
                        else:
                            text = _message_text(msg)
                            if text is not None:
                                on_message(text)
        except Exception as e:  # network blips: wait and reconnect
            if not stop.is_set():
                print(f"  chat connection dropped ({str(e)[:200]}); reconnecting")
                await asyncio.sleep(5)
