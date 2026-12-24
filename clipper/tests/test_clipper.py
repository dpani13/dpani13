import json
import random

import pytest
from upload_post import UploadPostError

from autoclip import edit, main, sources
from autoclip.detect import Detector
from autoclip.post import Poster, outcomes, profiles
from autoclip.store import Store


# ---------- detection ----------
def feed(det, start, seconds, people, text="hello there", same_user=False):
    found, n = [], 0
    for s in range(seconds):
        for _ in range(people):
            n += 1
            det.add(start + s, "spammer" if same_user else f"u{n}", text if text != "hello there" else f"hi {n}")
        if m := det.tick(start + s):
            found.append(m)
    return found


def test_spike_is_one_moment_with_a_mood():
    d = Detector()
    assert feed(d, 1000, 120, 2) == []
    got = feed(d, 1120, 12, 12, "LMAO") + feed(d, 1132, 60, 2)
    assert len(got) == 1 and got[0].mood == "funny" and got[0].score > 3
    assert 1120 <= got[0].at <= 1135


def test_steady_busy_chat_is_not_a_moment():
    assert feed(Detector(), 1000, 400, 40) == []


@pytest.mark.parametrize("text,same", [("1", False), ("!join", False), ("LMAO", True)])
def test_polls_commands_and_one_spammer_are_ignored(text, same):
    d = Detector()
    feed(d, 1000, 120, 2)
    assert feed(d, 1120, 15, 15, text, same) + feed(d, 1135, 40, 2) == []


def test_no_moment_before_normal_is_known():
    d = Detector()
    assert feed(d, 1000, 20, 1) + feed(d, 1020, 12, 20, "LMAO") + feed(d, 1032, 20, 1) == []


# ---------- chat parsing ----------
def test_messages():
    data = {"content": "[emote:1:KEKW] bro", "sender": {"username": "a"}}
    e = {"event": "App\\Events\\ChatMessageEvent", "data": json.dumps(data)}
    assert sources.kick_message(e) == ("a", "KEKW  bro")
    assert sources.kick_message({"event": "other"}) is None
    assert sources.twitch_message(":bob!bob@bob.tmi.twitch.tv PRIVMSG #kai :W : W") == ("bob", "W : W")


# ---------- safety ----------
def test_gambling_streams_are_skipped():
    words = main.config()["clips"]["skip_words"]
    assert main.blocked(sources.Live("", "chilling", ["slots"]), words) == "slots"
    assert not main.blocked(sources.Live("", "Christmas in town", ["irl"]), words)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "CLIPS", tmp_path)
    monkeypatch.setattr(edit, "render", lambda raw, out, *a: out.write_bytes(b"x"))
    raw = tmp_path / "raw.mp4"
    raw.write_bytes(b"x")
    return tmp_path, Store(tmp_path / "c.db"), raw


def make(ws, monkeypatch, transcribe):
    monkeypatch.setattr(edit, "transcribe", transcribe)
    from autoclip.detect import Moment
    c = {"site": "kick", "name": "n3on", "show": "N3on"}
    return ws[1].get(main.make_clip(ws[1], main.config()["clips"], c, Moment(1000, 4, "funny"), ws[2], 32))


def test_clean_clip_is_ready_and_bad_words_are_held(workspace, monkeypatch):
    assert make(workspace, monkeypatch, lambda *a: [(0, 1, "hello")])["status"] == "ready"
    workspace[2].write_bytes(b"x")
    assert make(workspace, monkeypatch, lambda *a: [(0, 1, "suicide")])["status"] == "held"


def test_unchecked_speech_is_held(workspace, monkeypatch):
    def broken(*a):
        raise OSError("no model")
    assert make(workspace, monkeypatch, broken)["status"] == "held"


# ---------- text ----------
def test_captions_do_not_overlap_and_text_cannot_inject_styling():
    words = [(0, .4, "one"), (.4, .8, "two"), (.8, 1.2, "three"), (1.25, 1.6, "{\\b1}four")]
    s = edit.subtitles("Hook 😂 {x}", "kick.com/n3on", words, 30)
    assert "😂" not in s and "(/B1)FOUR" in s and "{" not in s
    assert "0:00:00.00,0:00:01.25,Caption" in s
    title, caption = edit.write_text("Adin Ross", "win", "kick.com/adinross", random.Random(1))
    assert "Adin Ross" in title and "#adinross" in caption and "kick.com/adinross" in caption


# ---------- posting ----------
CFG = {"enabled": True, "platforms": ["youtube", "tiktok"], "max_per_day": 2, "min_gap_minutes": 20, "expire_hours": 6}
T = 1_000_000.0


class API:
    def __init__(self, *answers):
        self.answers, self.keys, self.files = list(answers), [], []

    def _next(self):
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    def upload_video(self, path, **kw):
        self.keys.append(kw["idempotency_key"])
        self.files.append(path.stem)
        return self._next()

    def get_status(self, rid):
        return self._next()


def ok(*names):
    return {"results": [{"platform": n, "success": True, "post_url": "http://x"} for n in names]}


def poster(tmp_path, api, **cfg):
    s = Store(tmp_path / "c.db")
    return s, Poster(s, tmp_path, {**CFG, **cfg}, "k", "me", api)


def test_best_clip_first_then_gap_and_daily_limit(tmp_path):
    api = API(ok("youtube", "tiktok"), ok("youtube", "tiktok"))
    s, p = poster(tmp_path, api)
    for score in (3, 9, 5):
        s.add("N3on", score, "t", "c", "ready", created=T)
    p.tick(T)
    p.tick(T + 60)      # too soon
    p.tick(T + 1300)
    p.tick(T + 9000)    # daily limit reached
    assert api.files == ["2", "3"] and s.get(2)["status"] == "posted"


def test_lost_connection_retries_with_the_same_key(tmp_path):
    api = API(UploadPostError("timeout"), {"request_id": "r"}, {"results": []}, ok("youtube", "tiktok"))
    s, p = poster(tmp_path, api)
    s.add("N3on", 3, "t", "c", "ready", created=T)
    for i in range(4):
        p.tick(T + i * 20)
    assert len(api.keys) == 2 and len(set(api.keys)) == 1 and s.get(1)["status"] == "posted"


def test_partial_failure_and_refusal_are_reported(tmp_path):
    half = {"results": {"youtube": {"success": True, "url": "u"}, "tiktok": {"success": False, "error": "nope"}}}
    s, p = poster(tmp_path, API(half, UploadPostError("bad key", status_code=401)))
    s.add("a", 9, "t", "c", "ready", created=T)
    s.add("b", 3, "t", "c", "ready", created=T)
    p.tick(T)
    p.tick(T + 1300)
    assert s.get(1)["status"] == "partial" and "nope" in s.get(1)["note"]
    assert s.get(2)["status"] == "failed" and "bad key" in s.get(2)["note"]


def test_held_and_old_clips_never_post(tmp_path):
    s, p = poster(tmp_path, API())
    s.add("a", 9, "t", "c", "held", created=T)
    s.add("b", 9, "t", "c", "ready", created=T - 7 * 3600)
    p.tick(T)
    assert [s.get(i)["status"] for i in (1, 2)] == ["held", "expired"]


def test_unconfirmed_upload_asks_a_person(tmp_path):
    s, p = poster(tmp_path, API({"request_id": "r"}, {"status": "pending"}))
    s.add("a", 9, "t", "c", "ready", created=T)
    p.tick(T)
    p.tick(T + 2000)
    assert s.get(1)["status"] == "check"


def test_answer_shapes():
    assert outcomes({"success": True, "request_id": "r"}) == {}

    class C:
        def list_users(self):
            return {"profiles": [{"username": "me", "social_accounts": {"tiktok": {"a": 1}, "youtube": ""}}]}
    assert profiles(C()) == {"me": ["tiktok"]}
