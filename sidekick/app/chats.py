"""Chats: one Managed Agents session each. Keeps a copy of the session's events and turns it into what the page shows."""
from __future__ import annotations

import re
import threading
import time

import anthropic

BETA = "managed-agents-2026-04-01"
TOOL_USES = ("agent.tool_use", "agent.mcp_tool_use")
LABELS = {
    "bash": "Ran a command", "read": "Read a file", "write": "Wrote a file", "edit": "Edited a file",
    "glob": "Looked for files", "grep": "Searched files", "web_search": "Searched the web",
    "web_fetch": "Opened a web page",
}
DETAIL_KEYS = ("command", "file_path", "path", "query", "url", "pattern")


def render(events, decided=None) -> tuple[list[dict], str]:
    """Replay a session's events in order into the transcript and one status:
    working, needs_you (an action waits for approval), budget, ended or idle."""
    decided = dict(decided or {})
    items, tool_items, over, stop, ended = [], {}, True, None, False
    for e in events:
        kind = e.type
        if kind == "user.message":
            items.append({"kind": "user", "text": _text(e.content)})
            over = False
        elif kind == "agent.message":
            if text := _text(e.content):
                items.append({"kind": "assistant", "text": text})
        elif kind in TOOL_USES:
            permission = getattr(e, "evaluated_permission", None)
            item = {"kind": "tool", "id": e.id, "label": LABELS.get(e.name, f"Used {e.name}"),
                    "detail": _detail(e.input),
                    "state": {"ask": "ask", "deny": "blocked"}.get(permission, "running")}
            tool_items[e.id] = item
            items.append(item)
        elif kind == "user.tool_confirmation":
            decided[e.tool_use_id] = e.result
        elif kind in ("agent.tool_result", "agent.mcp_tool_result"):
            use_id = getattr(e, "tool_use_id", None) or getattr(e, "mcp_tool_use_id", None)
            if (item := tool_items.get(use_id)) and item["state"] != "blocked":
                if decided.get(use_id) == "deny":
                    item["state"] = "declined"
                else:
                    item["state"] = "failed" if getattr(e, "is_error", False) else "done"
        elif kind == "session.error":
            items.append({"kind": "error", "text": getattr(e.error, "message", None) or "Something went wrong."})
        elif kind == "session.status_running":
            over = False
        elif kind == "session.status_idle":
            stop = e.stop_reason.type
            over = stop != "requires_action"
            if stop == "refusal" or getattr(e, "stop_details", None):
                items.append({"kind": "error", "text": "Claude declined to continue with this request."})
            elif stop == "retries_exhausted":
                items.append({"kind": "error", "text": "Anthropic's service kept failing, so this stopped. Send your message again to retry."})
        elif kind in ("session.status_terminated", "session.deleted"):
            over = ended = True

    for use_id, result in decided.items():
        if (item := tool_items.get(use_id)) and item["state"] == "ask":
            item["state"] = "running" if result == "allow" else "declined"
    if over:  # nothing is running any more, so a tool without a result was cut short
        for item in tool_items.values():
            if item["state"] in ("running", "ask"):
                item["state"] = "stopped"

    if ended:
        status = "ended"
    elif over:
        status = "budget" if stop == "budget_reached" else "idle"
    elif any(item["state"] == "ask" for item in tool_items.values()):
        status = "needs_you"
    else:
        status = "working"
    return items, status


def _text(content) -> str:
    return "\n\n".join(b.text for b in content or [] if getattr(b, "type", None) == "text").strip()


def _detail(tool_input) -> str:
    tool_input = tool_input or {}
    for key in DETAIL_KEYS:
        if isinstance(tool_input.get(key), str):
            return tool_input[key][:2000]
    return ", ".join(f"{k}: {v}" for k, v in tool_input.items())[:2000]


class Chat:
    def __init__(self, session_id: str):
        self.id = session_id
        self.lock = threading.Lock()
        self.events: list = []
        self.index: dict[str, int] = {}
        self.decided: dict[str, str] = {}
        self.version = 0
        self.loaded = False
        self.error = ""
        self.follower: threading.Thread | None = None
        self.wakes = 0
        self.unsynced: list[str] = []  # messages sent but not yet in our copy of the events
        self.expecting = False         # something was just sent, so work is about to start

    def replace(self, events) -> None:
        with self.lock:
            self.events, self.index = [], {}
            for event in events:
                self._put(event)
            self.loaded = True
            self.version += 1

    def add(self, event) -> None:
        with self.lock:
            self._put(event)
            self.version += 1

    def _put(self, event) -> None:
        event_id = getattr(event, "id", None)
        if not event_id:
            return  # live-preview and other events with no id carry nothing the page shows
        if event_id in self.index:
            self.events[self.index[event_id]] = event  # a queued event comes back once processed
        else:
            self.index[event_id] = len(self.events)
            self.events.append(event)

    def view(self) -> dict:
        with self.lock:
            items, status = render(self.events, self.decided)
            if self.error:
                items.append({"kind": "error", "text": self.error})
            if not self.loaded and not self.error:
                status = "loading"
            elif self.expecting and not self.error:
                items += [{"kind": "user", "text": text} for text in self.unsynced]
                status = "working" if status == "idle" else status
            return {"version": self.version, "items": items, "status": status}


class Chats:
    def __init__(self, client, brain, budget_cents: int = 500):
        self.client = client
        self.brain = brain
        self.budget_cents = budget_cents
        self.open: dict[str, Chat] = {}
        self.lock = threading.Lock()

    # --- the list of chats (kept locally; the sessions themselves live at Anthropic) ---

    def list(self) -> list[dict]:
        return self.brain.state["chats"]

    def new(self) -> dict:
        s = self.brain.ensure()
        options = {}
        if self.budget_cents > 0:
            options["budget"] = {"type": "limit",
                                 "max_list_cost": {"amount": str(self.budget_cents), "currency": "USD"}}
        session = self.client.beta.sessions.create(
            agent=s["agent_id"],
            environment_id=s["environment_id"],
            # The assistant can keep working and take new messages while a slow command runs.
            async_tools={"type": "enabled"},
            title="Sidekick chat",
            resources=[{
                "type": "memory_store",
                "memory_store_id": s["memory_store_id"],
                "access": "read_write",
                "instructions": "Your lasting notes about this person. Read them before you start; "
                                "keep them current as you learn more.",
            }],
            **options,
        )
        entry = {"id": session.id, "title": "New chat", "created": time.time()}
        with self.brain.lock:
            self.brain.state["chats"].insert(0, entry)
            self.brain.save()
        chat = self._chat(session.id)
        chat.replace([])
        return entry

    def _entry(self, session_id: str) -> dict:
        for entry in self.brain.state["chats"]:
            if entry["id"] == session_id:
                return entry
        raise KeyError(session_id)

    def _chat(self, session_id: str) -> Chat:
        self._entry(session_id)  # only chats this app created
        with self.lock:
            if session_id not in self.open:
                self.open[session_id] = Chat(session_id)
            return self.open[session_id]

    # --- what the page calls ---

    def view(self, session_id: str, sync: bool = False) -> dict:
        chat = self._chat(session_id)
        if sync or not (chat.loaded or chat.follower):
            self._wake(chat)
        return chat.view()

    def send(self, session_id: str, text: str, attached: list[str] | None = None) -> None:
        chat = self._chat(session_id)
        entry = self._entry(session_id)
        if entry["title"] == "New chat":
            with self.brain.lock:
                entry["title"] = " ".join(text.split())[:60] or "New chat"
                self.brain.save()
        if attached:
            text += "\n\n(Attached files: " + ", ".join(attached) + ")"
        self.client.beta.sessions.events.send(
            session_id, events=[{"type": "user.message", "content": [{"type": "text", "text": text}]}])
        self._wake(chat, sent=text)

    def decide(self, session_id: str, tool_use_id: str, allow: bool) -> None:
        chat = self._chat(session_id)
        result = "allow" if allow else "deny"
        self.client.beta.sessions.events.send(
            session_id, events=[{"type": "user.tool_confirmation", "tool_use_id": tool_use_id, "result": result}])
        with chat.lock:
            chat.decided[tool_use_id] = result
            chat.version += 1
        self._wake(chat)

    def stop(self, session_id: str) -> None:
        chat = self._chat(session_id)
        self.client.beta.sessions.events.send(session_id, events=[{"type": "user.interrupt"}])
        self._wake(chat)

    def raise_budget(self, session_id: str) -> int:
        """Lift this chat's spending limit to what it has spent plus one more allowance. Paused work resumes."""
        chat = self._chat(session_id)
        sessions = self.client.beta.sessions
        spent = int(sessions.retrieve(session_id).usage.list_cost.amount)
        limit = spent + max(self.budget_cents, 100)
        sessions.update(session_id, budget={"type": "limit", "max_list_cost": {"amount": str(limit), "currency": "USD"}})
        for _ in range(15):  # the pause lifts a moment after the update
            if sessions.retrieve(session_id).status != "idle":
                break
            time.sleep(1)
        self._wake(chat, sent="")
        return limit

    def upload(self, session_id: str, filename: str, data: bytes) -> str:
        """Put a file from the person's computer onto the chat's cloud computer. Returns where it landed."""
        self._chat(session_id)
        name = re.sub(r"[^A-Za-z0-9._-]", "_", filename.replace("\\", "/").rsplit("/", 1)[-1]).lstrip(".") or "file"
        uploaded = self.client.beta.files.upload(file=(name, data))
        self.client.beta.sessions.resources.add(session_id, file_id=uploaded.id, type="file", mount_path=f"/{name}")
        return f"/mnt/session/uploads/{name}"

    def outputs(self, session_id: str) -> list[dict]:
        """Files the assistant saved for the person in /mnt/session/outputs/."""
        self._chat(session_id)
        found = self.client.beta.files.list(scope_id=session_id, betas=[BETA])
        return [{"id": f.id, "name": f.filename, "size": getattr(f, "size_bytes", 0)}
                for f in found if getattr(f, "downloadable", False)]

    def download(self, session_id: str, file_id: str) -> tuple[str, bytes]:
        for f in self.outputs(session_id):  # only files that belong to this chat
            if f["id"] == file_id:
                return f["name"], self.client.beta.files.download(file_id).read()
        raise KeyError(file_id)

    # --- following a session until its turn is over ---

    def _wake(self, chat: Chat, sent: str | None = None) -> None:
        with chat.lock:
            chat.wakes += 1
            if sent is not None:
                chat.expecting = True
                if sent:
                    chat.unsynced.append(sent)
                chat.version += 1
            if chat.follower is None:
                chat.follower = threading.Thread(target=self._follow, args=(chat,), daemon=True)
                chat.follower.start()

    def _follow(self, chat: Chat) -> None:
        events = self.client.beta.sessions.events
        while True:
            with chat.lock:
                wakes = chat.wakes
            try:
                # The stream only carries new events, so open it first and fill in the past from the history.
                with events.stream(chat.id) as stream:
                    chat.replace(list(events.list(chat.id)))
                    with chat.lock:
                        chat.error = ""
                        if chat.wakes == wakes:  # our copy now includes everything that was sent
                            chat.expecting, chat.unsynced = False, []
                    if not self._over(chat):
                        for event in stream:
                            chat.add(event)
                            if self._over(chat):
                                break
            except anthropic.APIStatusError as error:
                if error.status_code < 500 and error.status_code not in (408, 409, 429):
                    chat.error = f"Couldn't reach this chat: {error.message}"
                    with chat.lock:
                        chat.loaded, chat.follower = True, None
                        chat.version += 1
                    return
            except anthropic.APIError:
                pass  # dropped connection: reconnect below
            with chat.lock:
                # Stop only if the turn is over and nothing was sent since this pass began.
                if self._over(chat, locked=True) and chat.wakes == wakes:
                    chat.follower = None
                    return
            time.sleep(1)

    @staticmethod
    def _over(chat: Chat, locked: bool = False) -> bool:
        if locked:
            return chat.loaded and render(chat.events)[1] in ("idle", "budget", "ended")
        with chat.lock:
            return chat.loaded and render(chat.events)[1] in ("idle", "budget", "ended")
