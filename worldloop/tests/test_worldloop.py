import datetime as dt
import random
import time

import numpy as np
import pytest

from app import finish as fin
from app.autopilot import Autopilot
from app.instagram import Instagram, InstagramError
from app.learn import weights
from app.render import Renderer, quality_warning
from app.store import Store
from app.worlds import new_idea


class FakeIG:
    def __init__(self):
        self.published, self.fail, self.status = [], None, "PUBLISHED"

    def token(self): return "t"
    def refresh_if_due(self): pass
    def upload(self, video, caption): return "c1"
    def container_status(self, cid): return self.status
    def metrics(self, mid): return {"views": 5}

    def publish(self, cid):
        self.published.append(cid)
        if self.fail:
            raise self.fail
        return "m1"


@pytest.fixture
def pilot(tmp_path):
    p = Autopilot(Store(tmp_path / "x.db"), FakeIG(), Renderer(demo=False), tmp_path)
    p.store.save_settings({"post_enabled": True, "post_times": ["18:00"]})
    return p


def approved(p):
    rid = p.add_idea()
    p.store.update(rid, status="approved")
    return rid


AT = dt.datetime(2027, 1, 5, 18, 1)


def test_slot_posts_once_and_only_when_due(pilot):
    a, b = approved(pilot), approved(pilot)
    pilot.post_tick(AT.replace(hour=17))
    pilot.post_tick(AT.replace(hour=20))
    assert pilot.ig.published == []
    pilot.post_tick(AT)
    pilot.post_tick(AT)
    assert pilot.ig.published == ["c1"]
    assert pilot.store.get(a)["status"] == "posted" and pilot.store.get(b)["status"] == "approved"


def test_unapproved_and_demo_never_post(pilot):
    pilot.store.update(pilot.add_idea(), status="review")
    pilot.post_tick(AT)
    approved(pilot)
    pilot.renderer.demo = True
    pilot.post_tick(AT)
    assert pilot.ig.published == []


@pytest.mark.parametrize("status,end", [("PUBLISHED", "posted"), ("FINISHED", "check")])
def test_lost_connection_never_double_posts(pilot, status, end):
    rid = approved(pilot)
    pilot.ig.fail, pilot.ig.status = InstagramError("timeout", uncertain=True), status
    pilot.post_tick(AT)
    assert pilot.store.get(rid)["status"] == "posting"
    pilot.ig.fail = None
    pilot.post_tick(AT)
    assert pilot.store.get(rid)["status"] == end
    assert len(pilot.ig.published) == 1


def test_malformed_publish_reply_is_not_retried(pilot):
    rid = approved(pilot)
    pilot.ig.fail = KeyError("id")
    pilot.post_tick(AT)
    assert pilot.store.get(rid)["status"] == "posting"


def test_autopilot_pauses_after_failures_and_can_restart(pilot):
    pilot.render = lambda r: pilot.store.update(r["id"], status="failed", message="no GPU")
    pilot.store.save_settings({"make_enabled": True})
    for _ in range(6):
        pilot.make_tick()
    assert len(pilot.store.list()) == 3 and not pilot.store.settings()["make_enabled"]
    pilot.store.save_settings({"make_enabled": True})
    pilot.store.kv_set("make_since", 3)
    pilot.make_tick()
    assert len(pilot.store.list()) == 4


def test_refused_post_returns_to_queue(pilot):
    rid = approved(pilot)
    pilot.ig.fail = InstagramError("bad token")
    pilot.post_tick(AT)
    r = pilot.store.get(rid)
    assert r["status"] == "approved" and "bad token" in r["message"]


def test_ideas_vary():
    recent, rng = [], random.Random(1)
    for _ in range(40):
        i = new_idea(recent, rng=rng)
        assert i["world"] not in {r["world"] for r in recent[:4]}
        assert "Made with AI" in i["caption"] and i["caption"].count("#") <= 5
        recent.insert(0, i)


def test_learning_is_bounded():
    now = time.time()
    rows = [{"idea": {"world": "stairs" if k % 2 else "library", "mood": "blue", "camera": "push"},
             "metrics": {"views": 100000 if k % 2 else 50}, "posted_at": now - 9e5} for k in range(10)]
    w = weights(rows, now)["world"]
    assert w["stairs"] == 2.5 and w["library"] == 0.4
    assert weights(rows[:4], now) == {}


def test_loop_and_sound_are_seamless():
    ramp = np.arange(40, dtype=np.uint8)[:, None, None, None] * np.ones((1, 4, 4, 3), np.uint8)
    out = fin.join_loop([ramp, ramp], fade=12)
    assert len(out) == 2 * 40 - 2 * 12
    assert abs(int(out[-1].mean()) - int(out[0].mean())) <= 4
    a = fin.ambient(3, 1).astype(int)
    assert np.abs(a[0] - a[-1]).max() < 3 * np.abs(np.diff(a, axis=0)).max()


def test_quality_warnings():
    assert quality_warning(np.zeros((97, 64, 64, 3), np.uint8)) == "Very dark"
    assert quality_warning(Renderer(demo=True).shot("", 3, lambda p: None)) == ""


class Resp:
    def __init__(self, body, code=200): self.body, self.status_code, self.ok = body, code, code < 400
    def json(self): return self.body


class HTTP:
    def __init__(self): self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if url.endswith("/me"): return Resp({"user_id": "9", "username": "u"})
        if url.endswith("/9/media"): return Resp({"id": "c", "uri": "https://rupload.facebook.com/ig-api-upload/v25.0/c"})
        if "rupload" in url: return Resp({"success": True})
        if url.endswith("/c"): return Resp({"status_code": "FINISHED"})
        if url.endswith("/media_publish"): return Resp({"id": "m"})
        return Resp({"access_token": "new"})


def client(tmp_path):
    (tmp_path / ".env").write_text("INSTAGRAM_TOKEN=secret\n")
    return Instagram(tmp_path / ".env", tmp_path / "token.json", HTTP(), lambda s: None)


def test_upload_is_ai_labelled(tmp_path):
    ig = client(tmp_path)
    v = tmp_path / "v.mp4"
    v.write_bytes(b"12345")
    assert ig.publish(ig.upload(v, "hi")) == "m"
    make = next(k for _, u, k in ig.http.calls if u.endswith("/9/media"))
    assert make["json"]["is_ai_generated"] is True and make["json"]["media_type"] == "REELS"
    up = next(k for _, u, k in ig.http.calls if "rupload" in u)
    assert up["headers"] == {"Authorization": "OAuth secret", "offset": "0", "file_size": "5"}


def test_token_refresh_and_replacement(tmp_path):
    ig = client(tmp_path)
    ig.refresh_if_due()
    assert ig.http.calls == [] and ig.token() == "secret"
    import json
    d = json.loads(ig.token_file.read_text()); d["at"] -= 8 * 86400
    ig.token_file.write_text(json.dumps(d))
    ig.refresh_if_due()
    assert ig.token() == "new"
    ig.env_file.write_text("INSTAGRAM_TOKEN=other")
    assert ig.token() == "other"
