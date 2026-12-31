import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.brain import Brain  # noqa: E402
from app.chats import Chats, render  # noqa: E402
from fake import FakeClient, text, tool  # noqa: E402


def make(tmp_path, **kw):
    client = FakeClient(**kw)
    brain = Brain(client, tmp_path / "state.json")
    return client, brain, Chats(client, brain, budget_cents=500)


def settle(chats, chat_id, want="idle", timeout=5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        view = chats.view(chat_id)
        if view["status"] == want:
            return view
        time.sleep(0.02)
    raise AssertionError(f"still {chats.view(chat_id)['status']}, wanted {want}")


def kinds(client):
    return [name for name, _ in client.calls]


def test_setup_happens_once_and_updates_in_place(tmp_path):
    client, brain, _ = make(tmp_path)
    brain.ensure()
    brain.ensure()
    assert kinds(client) == ["env", "memstore", "agent"]
    agent = client.calls[2][1]
    assert agent["model"] == {"id": "claude-opus-5-6", "effort": "medium"}
    assert [c["enabled"] for c in agent["tools"][0]["configs"]] == [False, False]

    Brain(client, tmp_path / "state.json").ensure()  # a restart reuses the saved ids
    assert kinds(client) == ["env", "memstore", "agent"]

    brain.set_web(True)
    assert kinds(client)[3:] == ["env.update", "agent.update"]
    assert client.calls[3][1]["config"]["networking"] == {"type": "unrestricted"}
    assert [c["enabled"] for c in client.calls[4][1]["tools"][0]["configs"]] == [True, True]


def test_a_chat_runs_to_an_answer(tmp_path):
    client, _, chats = make(tmp_path)
    chat = chats.new()
    session = client.calls[-1][1]
    assert session["async_tools"] == {"type": "enabled"}
    assert session["budget"]["max_list_cost"] == {"amount": "500", "currency": "USD"}
    assert session["resources"][0]["type"] == "memory_store"

    chats.send(chat["id"], "sort my receipts")
    view = settle(chats, chat["id"])
    assert [i["kind"] for i in view["items"]] == ["user", "tool", "assistant"]
    assert view["items"][1]["state"] == "done" and view["items"][1]["detail"] == "python3 /workspace/solve.py"
    assert view["items"][2]["text"] == "Done: sort my receipts"
    assert chats.list()[0]["title"] == "sort my receipts"

    chats.send(chat["id"], "now total them")  # a second turn on the same chat
    assert settle(chats, chat["id"])["items"][-1]["text"] == "Done: now total them"


def test_message_shows_at_once_even_before_the_server_echoes_it(tmp_path):
    client, _, chats = make(tmp_path, delay=0.3)
    chat = chats.new()
    chats.send(chat["id"], "hello")
    view = chats.view(chat["id"])
    assert view["status"] == "working" and view["items"][0] == {"kind": "user", "text": "hello"}
    assert [i["kind"] for i in settle(chats, chat["id"])["items"]].count("user") == 1


def test_approval_allow_and_deny(tmp_path):
    def script(s, said, delay):
        tool(s, "bash", {"command": "rm -r /workspace/old"}, permission="ask")
        s.emit("agent.message", content=text("Finished."))
        s.idle()

    for allow, state in ((True, "done"), (False, "declined")):
        client, _, chats = make(tmp_path / str(allow), script=script)
        chat = chats.new()
        chats.send(chat["id"], "clean up")
        ask = settle(chats, chat["id"], "needs_you")["items"][-1]
        assert ask["state"] == "ask"
        chats.decide(chat["id"], ask["id"], allow)
        view = settle(chats, chat["id"])
        assert view["items"][1]["state"] == state
        assert client.calls[-1][1]["result"] == ("allow" if allow else "deny")


def test_stop_interrupts(tmp_path):
    def script(s, said, delay):
        s.emit("agent.tool_use", name="bash", input={"command": "sleep 600"}, evaluated_permission="allow")

    client, _, chats = make(tmp_path, script=script)
    chat = chats.new()
    chats.send(chat["id"], "wait forever")
    settle(chats, chat["id"], "working")
    chats.stop(chat["id"])
    assert settle(chats, chat["id"])["items"][-1]["state"] == "stopped"


def test_budget_pause_and_raise(tmp_path):
    def script(s, said, delay):
        s.spent = 503
        s.idle("budget_reached")

    client, _, chats = make(tmp_path, script=script)
    chat = chats.new()
    chats.send(chat["id"], "big job")
    settle(chats, chat["id"], "budget")
    assert chats.raise_budget(chat["id"]) == 1003
    assert settle(chats, chat["id"])["items"][-1]["text"] == "Carrying on."


def test_files_in_and_out(tmp_path):
    client, _, chats = make(tmp_path)
    chat = chats.new()
    assert chats.upload(chat["id"], "C:\\Users\\me\\..\\my bill.pdf", b"%PDF") == "/mnt/session/uploads/my_bill.pdf"
    assert client.sessions_by_id[chat["id"]].resources[0]["mount_path"] == "/my_bill.pdf"
    chats.send(chat["id"], "explain this", ["/mnt/session/uploads/my_bill.pdf"])
    assert "my_bill.pdf" in settle(chats, chat["id"])["items"][0]["text"]

    client.make_output(client.sessions_by_id[chat["id"]], "summary.txt", b"hi")
    [made] = chats.outputs(chat["id"])  # the upload is not offered back as a download
    assert chats.download(chat["id"], made["id"]) == ("summary.txt", b"hi")
    other = chats.new()
    try:
        chats.download(other["id"], made["id"])
        raise AssertionError("downloaded another chat's file")
    except KeyError:
        pass


def test_only_this_apps_chats_are_reachable(tmp_path):
    _, _, chats = make(tmp_path)
    try:
        chats.view("sesn_someone_elses")
        raise AssertionError("opened an unknown session")
    except KeyError:
        pass


def test_render_reports_blocked_calls_and_refusals():
    events = [
        NS(type="user.message", id="1", content=text("do it")),
        NS(type="agent.tool_use", id="2", name="bash", input={"command": "x"}, evaluated_permission="deny"),
        NS(type="agent.tool_result", id="3", tool_use_id="2", is_error=True),
        NS(type="session.status_idle", id="4", stop_reason=NS(type="end_turn"), stop_details=NS(type="refusal")),
    ]
    items, status = render(events)
    assert status == "idle" and items[1]["state"] == "blocked" and items[2]["kind"] == "error"
