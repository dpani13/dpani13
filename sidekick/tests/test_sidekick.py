import os
import shutil
import subprocess
import threading
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest
from PIL import Image

from app.actions import HALT_TEXT, ActionError, Executor, Stopped, parse_keys
from app.agent import Agent, describe
from app.config import Settings, load_env
from app.main import Controller, is_stop
from app.screen import fit_size
from app.voice import FRAME, Segmenter, clean_transcript


# -- fakes ------------------------------------------------------------------------

class FakeDesktop:
    """A 2000x1000 'screen' captured at 4000x2000 pixels (like a high-density display)."""
    fail_safe = None

    def __init__(self):
        self.calls = []
        self.pos = (10, 10)

    def size(self):
        return 2000, 1000

    def grab(self):
        return Image.new("RGB", (4000, 2000), "white")

    def position(self):
        return self.pos

    def move(self, x, y, duration=0.0):
        self.pos = (x, y)
        self.calls.append(("move", x, y))

    def mouse_down(self, button="left"):
        self.calls.append(("down", button))

    def mouse_up(self, button="left"):
        self.calls.append(("up", button))

    def click(self, button="left", clicks=1):
        self.calls.append(("click", button, clicks))

    def scroll(self, dx, dy):
        self.calls.append(("scroll", dx, dy))

    def key_down(self, key):
        self.calls.append(("key_down", key))

    def key_up(self, key):
        self.calls.append(("key_up", key))

    def write(self, text):
        self.calls.append(("write", text))


def use(name, inp=None, id="t1", toolset="computer"):
    block = NS(type="tool_use", id=id, name=name, input=inp or {})
    if toolset:
        block.toolset_name = toolset
    return block


def said(text):
    return NS(type="text", text=text)


def turn(*blocks, stop_reason=None):
    tools = any(b.type == "tool_use" for b in blocks)
    return NS(content=list(blocks), stop_reason=stop_reason or ("tool_use" if tools else "end_turn"))


class FakeStream:
    def __init__(self, response):
        self.response = response

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter([NS(type="message_start"), NS(type="message_stop")])

    def get_final_message(self):
        return self.response


class FakeClient:
    """Plays back scripted Claude turns and records each request."""

    def __init__(self, *script):
        self.script = list(script)
        self.requests = []
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kwargs):
        # Snapshot the messages: the agent keeps appending to the same list.
        self.requests.append({**kwargs, "messages": [dict(m, content=list(m["content"])) for m in kwargs["messages"]]})
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item()
        return FakeStream(item)


class FakeUI:
    def __init__(self, answers=()):
        self.answers = list(answers)
        self.states = []
        self.questions = []

    def status(self, state, text):
        self.states.append((state, text))

    def ask(self, question):
        self.questions.append(question)
        return self.answers.pop(0) if self.answers else None


def make_agent(*script, answers=(), **settings):
    desktop = FakeDesktop()
    executor = Executor(desktop)
    ui = FakeUI(answers)
    agent = Agent(FakeClient(*script), executor, Settings(settle=0.0, **settings), ui)
    return agent, desktop, ui


def results_of(request):
    return [b for b in request["messages"][-1]["content"] if b.get("type") == "tool_result"]


def images_in(block):
    return [c for c in block.get("content", []) if isinstance(c, dict) and c.get("type") == "image"]


# -- screenshot sizing ------------------------------------------------------------

def test_fit_size_matches_claudes_own_resize():
    assert fit_size(1920, 1080, 1568, 1568) == (1456, 819)
    assert fit_size(1075, 1520, 1568, 1568) == (924, 1307)
    assert fit_size(800, 600, 1568, 1568) == (800, 600)


def test_screenshot_fits_the_limits_and_is_a_jpeg():
    ex = Executor(FakeDesktop())
    data = ex.screenshot()
    assert data[:2] == b"\xff\xd8"
    w, h = ex.shot_size
    assert max(w, h) <= 1400 and -(-w // 28) * -(-h // 28) <= 1568
    assert Image.open(__import__("io").BytesIO(data)).size == (w, h)


# -- actions ----------------------------------------------------------------------

def test_click_is_scaled_from_screenshot_to_screen():
    d = FakeDesktop()
    ex = Executor(d)
    ex.screenshot()
    sw, sh = ex.shot_size
    ex.run("left_click", {"coordinate": [sw / 2, sh / 2]})
    assert d.calls == [("move", 1000, 500), ("click", "left", 1)]


def test_click_variants_and_modifiers():
    d = FakeDesktop()
    ex = Executor(d)
    ex.run("double_click", {"coordinate": [0, 0]})
    ex.run("right_click", {})
    ex.run("left_click", {"coordinate": [0, 0], "text": "ctrl+shift"})
    assert ("click", "left", 2) in d.calls and ("click", "right", 1) in d.calls
    assert d.calls[-6:] == [("key_down", "ctrl"), ("key_down", "shift"), ("move", 0, 0),
                            ("click", "left", 1), ("key_up", "shift"), ("key_up", "ctrl")]


def test_out_of_bounds_and_bad_input_are_reported_not_run():
    d = FakeDesktop()
    ex = Executor(d)
    with pytest.raises(ActionError, match="outside"):
        ex.run("left_click", {"coordinate": [99999, 5]})
    with pytest.raises(ActionError):
        ex.run("left_click", {"coordinate": "here"})
    with pytest.raises(ActionError, match="Unknown action"):
        ex.run("teleport", {})
    with pytest.raises(ActionError, match="Unknown key"):
        ex.run("key", {"text": "ctrl+banana"})
    assert d.calls == []


def test_keys_type_scroll_drag():
    d = FakeDesktop()
    ex = Executor(d)
    ex.run("key", {"text": "ctrl+s"})
    assert d.calls == [("key_down", "ctrl"), ("key_down", "s"), ("key_up", "s"), ("key_up", "ctrl")]
    d.calls.clear()
    ex.run("key", {"text": "Tab", "repeat": 3})
    assert d.calls == [("key_down", "tab"), ("key_up", "tab")] * 3
    d.calls.clear()
    ex.run("type", {"text": "héllo"})
    ex.run("scroll", {"scroll_direction": "down", "scroll_amount": 4})
    ex.run("scroll", {"scroll_direction": "right", "scroll_amount": 2})
    assert d.calls == [("write", "héllo"), ("scroll", 0, -4), ("scroll", 2, 0)]
    d.calls.clear()
    ex.screenshot()
    sw, sh = ex.shot_size
    ex.run("left_click_drag", {"start_coordinate": [0, 0], "coordinate": [sw, sh]})
    assert d.calls == [("move", 0, 0), ("down", "left"), ("move", 1999, 999), ("up", "left")]


def test_parse_keys():
    assert parse_keys("Return") == ["enter"]
    assert parse_keys("alt+Tab") == ["alt", "tab"]
    assert parse_keys("ctrl++") == ["ctrl", "+"]
    assert parse_keys("Page_Down") == ["pagedown"]
    assert parse_keys("super")[0] in ("win", "command")


def test_cursor_position_is_reported_in_screenshot_pixels():
    d = FakeDesktop()
    ex = Executor(d)
    ex.screenshot()
    d.pos = (1000, 500)
    sw, sh = ex.shot_size
    assert ex.run("cursor_position", {}).text == f"X={round(sw / 2)}, Y={round(sh / 2)}"


def test_zoom_returns_the_region_at_full_detail():
    ex = Executor(FakeDesktop())
    ex.screenshot()
    image = Image.open(__import__("io").BytesIO(ex.run("zoom", {"region": [0, 0, 100, 50]}).image))
    assert image.size[0] > 100  # more pixels than the same area of the screenshot
    assert image.size[0] <= ex.shot_size[0] and image.size[1] <= ex.shot_size[1]
    with pytest.raises(ActionError):
        ex.run("zoom", {"region": [5, 5, 5, 5]})


def test_keys_are_released_when_an_action_fails():
    d = FakeDesktop()
    d.click = lambda **k: (_ for _ in ()).throw(RuntimeError("boom"))
    ex = Executor(d)
    with pytest.raises(ActionError, match="boom"):
        ex.run("left_click", {"coordinate": [1, 1], "text": "shift"})
    assert d.calls[-1] == ("key_up", "shift") and ex.injecting is False


def test_stop_interrupts_a_wait_and_the_corner_failsafe_stops():
    ex = Executor(FakeDesktop())
    threading.Timer(0.05, ex.stop.set).start()
    start = time.time()
    with pytest.raises(Stopped):
        ex.run("wait", {"duration": 30})
    assert time.time() - start < 2

    class Corner(Exception):
        pass

    d = FakeDesktop()
    d.fail_safe = Corner
    d.click = lambda **k: (_ for _ in ()).throw(Corner())
    ex = Executor(d)
    with pytest.raises(Stopped):
        ex.run("left_click", {"coordinate": [1, 1]})
    assert ex.stop.is_set()


# -- the Claude loop --------------------------------------------------------------

def test_a_batch_runs_in_order_and_gets_a_screenshot_back():
    agent, d, ui = make_agent(
        turn(use("left_click", {"coordinate": [10, 10]}, "a"), use("type", {"text": "cats"}, "b"),
             use("key", {"text": "Return"}, "c")),
        turn(said("Searched for cats.")),
    )
    assert agent.run("search for cats") == "Searched for cats."
    assert [c[0] for c in d.calls] == ["move", "click", "write", "key_down", "key_up"]

    first, second = agent.client.requests
    assert first["tools"][0] == {"type": "computer_toolset_20260801"}
    assert first["model"] == "claude-opus-5-6" and first["fallbacks"] == "default"
    opening = first["messages"][0]["content"]
    assert opening[0] == {"type": "text", "text": "search for cats"} and opening[1]["type"] == "image"

    results = results_of(second)
    assert [r["tool_use_id"] for r in results] == ["a", "b", "c"]
    assert all(r["toolset_name"] == "computer" and not r.get("is_error") for r in results)
    assert [len(images_in(r)) for r in results] == [0, 0, 1]  # one automatic screenshot, on the last
    assert ("acting", "Typing “cats”") in ui.states


def test_no_extra_screenshot_when_the_batch_ends_with_one():
    agent, _, _ = make_agent(turn(use("left_click", {"coordinate": [1, 1]}, "a"), use("screenshot", {}, "b")),
                             turn(said("ok")))
    agent.run("go")
    results = results_of(agent.client.requests[1])
    assert [len(images_in(r)) for r in results] == [0, 1]


def test_a_failed_action_halts_the_rest_of_the_batch():
    agent, d, _ = make_agent(
        turn(use("left_click", {"coordinate": [1, 1]}, "a"), use("left_click", {"coordinate": [99999, 1]}, "b"),
             use("type", {"text": "never"}, "c")),
        turn(said("Couldn't do it.")),
    )
    agent.run("go")
    a, b, c = results_of(agent.client.requests[1])
    assert not a.get("is_error")
    assert b["is_error"] and "outside" in b["content"]
    assert c["is_error"] and c["content"] == HALT_TEXT
    assert ("write", "never") not in d.calls


def test_ask_user_waits_for_an_answer():
    agent, d, ui = make_agent(
        turn(use("ask_user", {"question": "Send the email to Dana?"}, "q", toolset=None)),
        turn(use("left_click", {"coordinate": [5, 5]}, "s")),
        turn(said("Sent.")),
        answers=["yes"],
    )
    assert agent.run("send it") == "Sent."
    assert ui.questions == ["Send the email to Dana?"]
    result = results_of(agent.client.requests[1])[0]
    assert result["content"] == "The user answered: yes" and "toolset_name" not in result


def test_stopping_at_a_question_runs_nothing_more():
    agent, d, _ = make_agent(
        turn(use("ask_user", {"question": "Delete it?"}, "q", toolset=None),
             use("key", {"text": "Delete"}, "k")),
        turn(said("should never be requested")),
    )
    assert agent.run("delete the file") == "Stopped."
    assert d.calls == [] and len(agent.client.requests) == 1
    # Every tool call still got a result, so the conversation can continue.
    tail = agent.messages[-1]
    assert tail["role"] == "user" and [b["is_error"] for b in tail["content"]] == [True, True]


def test_the_next_request_after_a_stop_continues_the_same_conversation():
    agent, _, _ = make_agent(
        turn(use("ask_user", {"question": "Sure?"}, "q", toolset=None)),
        turn(said("Hello again.")),
    )
    agent.run("first")
    assert agent.run("second") == "Hello again."
    messages = agent.client.requests[1]["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    kinds = [b["type"] for b in messages[-1]["content"]]
    assert kinds == ["tool_result", "text", "image"]  # results first, then the new request


def test_what_the_user_says_mid_task_reaches_claude():
    agent, _, _ = make_agent(
        lambda: (agent.steer("make it blue instead"),
                 turn(use("left_click", {"coordinate": [5, 5]}, "a")))[1],
        turn(said("Made it blue.")),
    )
    agent.run("make it red")
    tail = agent.client.requests[1]["messages"][-1]["content"]
    assert tail[-1]["type"] == "text" and "make it blue instead" in tail[-1]["text"]


def test_refusal_and_running_out_of_steps():
    agent, _, _ = make_agent(turn(stop_reason="refusal"))
    assert "can't help" in agent.run("something")
    loop = [turn(use("wait", {"duration": 0}, f"w{i}")) for i in range(3)]
    agent, _, _ = make_agent(*loop, max_steps=3)
    assert "more steps" in agent.run("loop forever")


def test_optional_features_are_dropped_if_the_api_rejects_them():
    class Rejected(Exception):
        pass

    agent, _, _ = make_agent(Rejected("fallbacks: unknown field"), turn(said("Hi.")))
    agent.bad_request = (Rejected,)
    assert agent.run("hello") == "Hi."
    first, second = agent.client.requests
    assert "fallbacks" in first and "fallbacks" not in second and "betas" not in second


def test_a_long_session_starts_fresh_with_a_summary():
    agent, _, _ = make_agent(turn(said("One.")), turn(said("Two.")), reset_images=1)
    agent.run("first thing")
    agent.run("second thing")
    messages = agent.client.requests[1]["messages"]
    assert len(messages) == 1
    assert "first thing" in messages[0]["content"][0]["text"] and "One." in messages[0]["content"][0]["text"]


def test_describe():
    assert describe("left_click", {"coordinate": [1, 2]}) == "Clicking"
    assert describe("key", {"text": "ctrl+s"}) == "Pressing ctrl+s"
    assert describe("type", {"text": "x" * 100}).endswith("…”")


# -- routing what the user says ---------------------------------------------------

class FakeBar:
    def __init__(self):
        self.asking = False
        self.answers, self.states, self.cancelled = [], [], 0

    def set_state(self, state, text):
        self.states.append((state, text))

    def set_mic(self, label):
        pass

    def answer(self, text):
        self.answers.append(text)

    def cancel_question(self):
        self.cancelled += 1


class FakeAgent:
    def __init__(self):
        self.stop = threading.Event()
        self.steers, self.ran = [], []
        self.release = threading.Event()

    def steer(self, text):
        self.steers.append(text)

    def take_steers(self):
        return []

    def run(self, request):
        self.ran.append(request)
        self.release.wait(2)
        return "Done."


def test_stop_words():
    assert is_stop("Stop.") and is_stop("never mind") and is_stop("STOP IT!")
    assert not is_stop("stop the music in Spotify")


def test_controller_routes_requests_nudges_answers_and_stop():
    agent, bar = FakeAgent(), FakeBar()
    c = Controller(agent, bar)
    c.submit("open the calculator")
    for _ in range(100):
        if agent.ran:
            break
        time.sleep(0.01)
    assert agent.ran == ["open the calculator"] and c.running

    c.submit("use the scientific one")          # a nudge while it works
    assert agent.steers == ["use the scientific one"]
    bar.asking = True
    c.submit("yes")                             # an answer to a question on screen
    assert bar.answers == ["yes"]
    bar.asking = False
    c.submit("Stop!")
    assert agent.stop.is_set() and bar.cancelled == 1

    agent.release.set()
    for _ in range(100):
        if not c.running:
            break
        time.sleep(0.01)
    assert not c.running and bar.states[-1] == ("idle", "Done.")


# -- voice ------------------------------------------------------------------------

def test_segmenter_finds_speech_between_silences():
    rng = np.random.default_rng(0)
    quiet = lambda n: (rng.standard_normal(FRAME * n) * 0.001).astype("float32")
    loud = lambda n: (np.sin(np.arange(FRAME * n) * 0.2) * 0.2).astype("float32")
    audio = np.concatenate([quiet(30), loud(20), quiet(40), loud(2), quiet(40)])
    seg, found = Segmenter(), []
    for i in range(0, len(audio), FRAME):
        out = seg.feed(audio[i:i + FRAME])
        if out is not None:
            found.append(out)
    assert len(found) == 1                       # the 60 ms click is ignored
    assert 20 * FRAME <= len(found[0]) <= 60 * FRAME


def test_phantom_transcripts_are_dropped():
    assert clean_transcript(" Thank you. ") == ""
    assert clean_transcript("you") == ""
    assert clean_transcript("  open   my email ") == "open my email"


def test_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("SIDEKICK_EFFORT", raising=False)
    monkeypatch.setenv("SIDEKICK_MODEL", "already-set")
    env = tmp_path / ".env"
    env.write_text("# comment\nSIDEKICK_EFFORT=medium   # inline note\nSIDEKICK_MODEL=from-file\nEMPTY=\n")
    load_env(env)
    settings = Settings.from_env()
    assert settings.effort == "medium" and settings.model == "already-set"
    assert "EMPTY" not in os.environ


# -- the real mouse and keyboard, on a display ------------------------------------

@pytest.mark.skipif(not (os.environ.get("DISPLAY") and shutil.which("xterm")),
                    reason="needs a display and xterm")
def test_real_desktop_types_into_a_real_window(tmp_path):
    from app.desktop import PyAutoGuiDesktop

    out = tmp_path / "out.txt"
    term = subprocess.Popen(["xterm", "-geometry", "100x30+200+200", "-fa", "Monospace", "-fs", "12"])
    try:
        time.sleep(1.5)
        desktop = PyAutoGuiDesktop()
        executor = Executor(desktop)
        ui = FakeUI()
        sw, sh = fit_size(*desktop.grab().size, 1400, 1568)
        w, h = desktop.size()
        inside = [round(500 * sw / w), round(400 * sh / h)]  # a point inside the terminal
        client = FakeClient(
            turn(use("left_click", {"coordinate": inside}, "a"),
                 use("type", {"text": f"echo sidekick-was-here > {out}"}, "b"),
                 use("key", {"text": "Return"}, "c")),
            turn(said("Done.")),
        )
        agent = Agent(client, executor, Settings(), ui)
        assert agent.run("write the file") == "Done."
        for _ in range(30):
            if out.exists() and out.read_text().strip():
                break
            time.sleep(0.1)
        assert out.read_text().strip() == "sidekick-was-here"
        shot = images_in(results_of(client.requests[1])[-1])
        assert shot, "the result should carry a screenshot of the real screen"
    finally:
        term.kill()
