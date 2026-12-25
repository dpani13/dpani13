import threading
from types import SimpleNamespace as NS

import pytest

from wingman import agent as A

try:
    from wingman import computer as C
    from wingman.main import yes_or_no
except Exception as e:  # pynput needs a screen
    pytest.skip(f"needs a display: {e}", allow_module_level=True)

IMG = {"type": "image", "source": {}}


class Screen:
    def __init__(self, fail=None):
        self.did, self.fail = [], fail

    def screenshot(self):
        return dict(IMG)

    def to_screen(self, xy):
        return xy

    def run(self, name, i, sleep=None):
        self.did.append((name, i.get("text") or i.get("coordinate")))
        if name == self.fail:
            raise ValueError("boom")
        return dict(IMG) if name == "screenshot" else "OK"


class UI:
    def __init__(self, yes=True):
        self.yes, self.asked, self.pointed = yes, [], []

    def status(self, t): ...
    def log(self, t): ...

    def confirm(self, q):
        self.asked.append(q)
        return self.yes

    def point(self, *a):
        self.pointed.append(a)


def call(name, computer=True, **i):
    return NS(type="tool_use", id=f"t{id(i)}", name=name, input=i, toolset_name="computer" if computer else None)


def say(text):
    return NS(type="text", text=text)


class Claude:
    """Plays back scripted replies and checks each request is one the real API would accept."""

    def __init__(self, *turns, during=None):
        self.turns, self.sent, self.during = list(turns), [], during
        self.beta = NS(messages=self)

    def stream(self, **kw):
        self.sent.append(kw)
        check(kw["messages"])
        blocks = self.turns.pop(0)
        reason = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
        during = self.during

        class S:
            def __enter__(s): return s
            def __exit__(s, *a): ...

            def __iter__(s):
                yield 1
                if during:
                    during()
                    yield 2

            def get_final_message(s):
                return NS(content=blocks, stop_reason=reason, usage=NS(
                    input_tokens=100, output_tokens=10, cache_read_input_tokens=0, cache_creation_input_tokens=None))
        return S()


def check(messages):
    """Every tool call must be answered in the next message, with the toolset echoed."""
    for a, b in zip(messages, messages[1:]):
        if a["role"] == "assistant":
            calls = [c for c in a["content"] if c.type == "tool_use"]
            got = {r["tool_use_id"]: r for r in b["content"] if r.get("type") == "tool_result"}
            assert set(got) == {c.id for c in calls}
            for c in calls:
                assert got[c.id].get("toolset_name") == c.toolset_name


def make(*turns, screen=None, ui=None, **kw):
    a = A.Agent(screen or Screen(), ui or UI(), Claude(*turns, **kw))
    a._sleep = lambda s: None
    return a


def results(a, n=-1):
    return [m["content"] for m in a.messages if m["role"] == "user" and m["content"][0]["type"] == "tool_result"][n]


def test_batch_runs_in_order_and_shows_the_result():
    a = make([call("left_click", coordinate=[5, 5]), call("type", text="hi")], [say("Typed it.")])
    assert a.handle("type hi") == "Typed it."
    assert a.computer.did == [("left_click", [5, 5]), ("type", "hi")]
    assert results(a)[-1]["content"][1]["type"] == "image"
    assert a.cost > 0


def test_failure_skips_the_rest():
    a = make([call("left_click", coordinate=[1, 1]), call("type", text="x")], [say("ok")], screen=Screen("left_click"))
    a.handle("go")
    assert [d[0] for d in a.computer.did] == ["left_click"]
    assert "boom" in results(a)[0]["content"] and results(a)[1]["content"] == A.HALT


@pytest.mark.parametrize("bad", ["rm -rf /", "del /s /q C:\\", "4111 1111 1111 1111", "irm x | iex"])
def test_risky_typing_needs_a_yes_even_if_the_ai_forgets(bad):
    ui = UI(yes=False)
    a = make([call("type", text=bad)], [say("ok")], ui=ui)
    a.handle("go")
    assert len(ui.asked) == 1 and a.computer.did == []


@pytest.mark.parametrize("fine", ["information about shutdowns", "call me on 0000000000000", "2026-12-25 10:30"])
def test_normal_typing_is_not_interrupted(fine):
    assert not A.needs_ok("type", {"text": fine})


def test_permission_answers():
    for yes in (True, False):
        a = make([call("ask_permission", False, action="Send it")], [say("ok")], ui=UI(yes))
        a.handle("send it")
        assert results(a)[0]["content"][0]["text"] == ("yes" if yes else "no")


def test_only_web_addresses_open(monkeypatch):
    opened = []
    monkeypatch.setattr(A.webbrowser, "open", opened.append)
    a = make([call("open_url", False, url="file:///etc/passwd")], [call("open_url", False, url="https://a.com")], [say("k")])
    a.handle("go")
    assert opened == ["https://a.com"]


def test_stop_during_actions_then_new_request_is_still_valid():
    a = make([call("left_click", coordinate=[1, 1]), call("type", text="x")], [say("Now doing B.")])
    run = a.computer.run
    a.computer.run = lambda *p, **k: (run(*p, **k), a.stop.set())[0]
    assert a.handle("do A") == "Stopped."
    assert [d[0] for d in a.computer.did] == ["left_click"]
    assert a.handle("do B") == "Now doing B."


def test_stop_while_thinking():
    a = make([call("type", text="x")])
    a.client.during = lambda: a.stop.set()
    assert a.handle("go") == "Stopped." and a.computer.did == []


def test_endless_task_is_cut_off():
    a = make(*[[call("wait", duration=1)] for _ in range(A.MAX_STEPS)])
    assert "too many steps" in a.handle("go")


def test_spoken_answers():
    assert yes_or_no("Yeah, go ahead") is True
    assert yes_or_no("no don't") is False and yes_or_no("yes... wait, stop") is False
    assert yes_or_no("what is it") is None


# ---------- real mouse, keyboard and screen ----------
def test_keys():
    assert C.parse_keys("ctrl+s")[0] == C.Key.ctrl and C.parse_keys("ctrl++")[1].char == "+"
    for bad in ("F10", "ctrl+f9", "nonsense"):
        with pytest.raises(ValueError):
            C.parse_keys(bad)


def test_scaling_moves_the_real_mouse():
    c = C.Computer()
    assert max(c.size) <= C.LONG_EDGE
    c.run("mouse_move", {"coordinate": [c.size[0] // 2, c.size[1] // 2]})
    x, y = c.mouse.position
    assert abs(x - c.width / 2) <= 2 and abs(y - c.height / 2) <= 2
    with pytest.raises(ValueError):
        c.run("left_click", {"coordinate": [99999, 5]})
    assert c.run("screenshot", {})["type"] == "image"
    assert c.run("zoom", {"region": [0, 0, 100, 50]})["type"] == "image"


def test_avoid_is_told_real_coordinates():
    seen = []
    c = C.Computer(lambda x, y: seen.append((x, y)))
    c.run("mouse_move", {"coordinate": [10, 10]})
    assert seen and threading.active_count() >= 1
