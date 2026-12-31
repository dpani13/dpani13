"""A stand-in for the Anthropic client, so Sidekick can be tested and previewed without an account."""
from __future__ import annotations

import itertools
import queue
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace as NS


def text(value):
    return [NS(type="text", text=value)]


class FakeSession:
    def __init__(self, session_id, budget):
        self.id, self.budget, self.spent = session_id, budget, 0
        self.status = "idle"
        self.history, self.streams, self.resources = [], [], []
        self.lock = threading.Lock()

    def emit(self, kind, **fields):
        event = NS(type=kind, id=f"sevt_{len(self.history)}_{self.id}", processed_at=datetime.now(timezone.utc), **fields)
        with self.lock:
            self.history.append(event)
            for stream in self.streams:
                stream.put(event)
        return event

    def idle(self, reason="end_turn"):
        self.status = "idle"
        self.emit("session.status_idle", stop_reason=NS(type=reason), stop_details=None)


class FakeClient:
    """`script(session, text)` plays the assistant: it emits events in reply to each user message."""

    def __init__(self, script=None, delay=0.0):
        self.script, self.delay = script or reply_simply, delay
        self.sessions_by_id, self.calls, self.files_by_id = {}, [], {}
        self.ids = itertools.count(1)
        self.api_key = "test"
        made = lambda prefix: lambda **kw: self._made(prefix, kw)
        changed = lambda prefix: lambda _id, **kw: self._made(prefix + ".update", kw)
        self.beta = NS(
            environments=NS(create=made("env"), update=changed("env")),
            memory_stores=NS(create=made("memstore")),
            agents=NS(create=made("agent"), update=changed("agent")),
            sessions=NS(create=self._session, retrieve=self._retrieve, update=self._update,
                        events=NS(send=self._send, list=self._list, stream=self._stream),
                        resources=NS(add=self._add_resource)),
            files=NS(upload=self._upload, list=self._files, download=self._download),
        )

    def _made(self, prefix, kw):
        self.calls.append((prefix, kw))
        return NS(id=f"{prefix}_{next(self.ids)}", version=1)

    def _session(self, **kw):
        self.calls.append(("session", kw))
        session = FakeSession(f"sesn_{next(self.ids)}", kw.get("budget"))
        self.sessions_by_id[session.id] = session
        return session

    def _retrieve(self, session_id):
        s = self.sessions_by_id[session_id]
        return NS(id=s.id, status=s.status, usage=NS(list_cost=NS(amount=str(s.spent), currency="USD")))

    def _update(self, session_id, **kw):
        s = self.sessions_by_id[session_id]
        s.budget = kw["budget"]
        s.status = "running"
        s.emit("session.status_running")
        threading.Thread(target=lambda: (time.sleep(self.delay), s.emit("agent.message", content=text("Carrying on.")), s.idle()), daemon=True).start()

    def _send(self, session_id, events):
        s = self.sessions_by_id[session_id]
        for event in events:
            self.calls.append((event["type"], event))
            if event["type"] == "user.message":
                said = event["content"][0]["text"]
                s.emit("user.message", content=text(said))
                threading.Thread(target=self._run, args=(s, said), daemon=True).start()
            elif event["type"] == "user.tool_confirmation":
                s.emit("user.tool_confirmation", tool_use_id=event["tool_use_id"], result=event["result"])
                s.answers.put(event["result"])
            elif event["type"] == "user.interrupt":
                s.idle()

    def _run(self, s, said):
        s.status = "running"
        s.emit("session.status_running")
        s.answers = queue.Queue()
        self.script(s, said, self.delay)

    def _list(self, session_id, **_):
        with self.sessions_by_id[session_id].lock:
            return list(self.sessions_by_id[session_id].history)

    def _stream(self, session_id, **_):
        s, q = self.sessions_by_id[session_id], queue.Queue()
        with s.lock:
            s.streams.append(q)

        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                with s.lock:
                    s.streams.remove(q)

            def __iter__(self):
                while True:
                    try:
                        yield q.get(timeout=5)
                    except queue.Empty:
                        return  # like the real server: the stream can end with no error

        return Stream()

    def _add_resource(self, session_id, **kw):
        self.sessions_by_id[session_id].resources.append(kw)

    def _upload(self, file):
        file_id = f"file_{next(self.ids)}"
        self.files_by_id[file_id] = NS(id=file_id, filename=file[0], data=file[1], downloadable=False, size_bytes=len(file[1]), scope=None)
        return self.files_by_id[file_id]

    def _files(self, scope_id, betas):
        return [f for f in self.files_by_id.values() if f.scope == scope_id]

    def _download(self, file_id):
        return NS(read=lambda: self.files_by_id[file_id].data)

    def make_output(self, session, name, data):
        file_id = f"file_{next(self.ids)}"
        self.files_by_id[file_id] = NS(id=file_id, filename=name, data=data, downloadable=True, size_bytes=len(data), scope=session.id)


def tool(s, name, tool_input, permission="allow", delay=0.0, error=False):
    use = s.emit("agent.tool_use", name=name, input=tool_input, evaluated_permission=permission)
    if permission == "ask":
        s.emit("session.status_idle", stop_reason=NS(type="requires_action"), stop_details=None)
        answer = s.answers.get()
        s.emit("session.status_running")
        error = answer == "deny"
    time.sleep(delay)
    s.emit("agent.tool_result", tool_use_id=use.id, is_error=error or permission == "deny", content=text("ok"))


def reply_simply(s, said, delay):
    tool(s, "bash", {"command": "python3 /workspace/solve.py"}, delay=delay)
    s.emit("agent.message", content=text(f"Done: {said}"))
    s.idle()
