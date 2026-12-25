import io

import numpy as np
import pytest
from PIL import Image

from app.moves import FORMATS, FRAMES, MOVES, SPEEDS, build_prompt, size
from app.render import Renderer, demo_clip
from app.store import Store
from app.studio import Studio


@pytest.fixture
def studio(tmp_path):
    return Studio(Store(tmp_path / "x.db"), Renderer(demo=True), tmp_path / "clips")


def photo():
    arr = np.zeros((300, 500, 3), np.uint8)
    arr[:, :250] = (200, 40, 40)  # left half red, right half black
    return Image.fromarray(arr)


def test_prompt_has_subject_move_and_look():
    p = build_prompt("  a fox   in snow. ", "orbit", "noir")
    assert p.startswith("A fox in snow.") or p.startswith("a fox in snow.")
    assert "orbits" in p and "black and white" in p
    assert ".." not in p


def test_prompt_without_words_still_describes_the_move():
    assert build_prompt("", "push_in", "none").startswith("The camera pushes in")


def test_sizes_suit_the_model():
    for f in FORMATS:
        for s in SPEEDS:
            w, h = size(f["key"], s["key"])
            assert w % 32 == 0 and h % 32 == 0
    assert all((n - 1) % 8 == 0 for n in FRAMES.values())


def textured():
    yy, xx = np.mgrid[0:300, 0:500]
    v = (np.sin(xx / 23) * np.cos(yy / 17) * 120 + 128 + xx / 5).clip(0, 255).astype(np.uint8)
    return Image.fromarray(np.dstack([v, v, v]))


@pytest.mark.parametrize("move", [m["key"] for m in MOVES])
def test_every_move_renders_in_demo(move):
    frames = demo_clip(move, 1, 64, 96, 9, textured(), lambda p: None)
    assert frames.shape == (9, 96, 64, 3) and frames.dtype == np.uint8
    moved = np.abs(frames[0].astype(int) - frames[-1].astype(int)).mean()
    assert (moved == 0) if move == "locked" else (moved > 0.5)


def test_push_in_ends_closer_than_it_starts():
    # A centred dot covers more of the frame after pushing in.
    img = Image.new("RGB", (400, 400))
    for x in range(180, 220):
        for y in range(180, 220):
            img.putpixel((x, y), (255, 255, 255))
    frames = demo_clip("push_in", 1, 64, 64, 9, img, lambda p: None)
    assert (frames[-1] > 128).sum() > (frames[0] > 128).sum()


def test_request_needs_words_or_a_picture(studio):
    with pytest.raises(ValueError, match="Describe the shot"):
        studio.request("  ", "orbit", "none", "tall", 3)
    with pytest.raises(ValueError, match="Pick a camera move"):
        studio.request("a fox", "barrel_roll", "none", "tall", 3)
    with pytest.raises(ValueError):
        studio.request("a fox", "orbit", "none", "tall", 30)


def test_clip_renders_to_a_playable_file(studio):
    cid = studio.request("a fox in snow", "orbit", "film", "square", 2)
    assert studio.render_next() is True
    c = studio.store.get(cid)
    assert c["status"] == "done" and c["progress"] == 1 and c["took"] >= 0
    assert studio.video(cid).stat().st_size > 2000 and studio.thumb(cid).exists()
    assert studio.render_next() is False


def test_picture_is_kept_and_reused_for_another_take(studio):
    first = studio.request("", "push_in", "none", "wide", 2, image=photo())
    second = studio.request("", "pull_back", "none", "wide", 2, source_of=first)
    assert studio.store.get(second)["has_image"] == 1 and studio.source(second).exists()
    studio.render_next()
    w, h = size("wide", "fast")
    thumb = Image.open(studio.thumb(first))
    assert thumb.size == (w, h)
    assert np.asarray(thumb)[h // 2, 5, 0] > 120  # the red half of the photo is on screen


def test_failed_render_is_reported_and_queue_moves_on(studio):
    def boom(*a, **k): raise RuntimeError("Out of video memory")
    cid = studio.request("a fox", "orbit", "none", "tall", 2)
    ok = studio.request("a cat", "orbit", "none", "tall", 2)
    real, studio.renderer.clip = studio.renderer.clip, boom
    studio.render_next()
    studio.renderer.clip = real
    assert studio.store.get(cid)["status"] == "failed"
    assert "Out of video memory" in studio.store.get(cid)["message"]
    studio.render_next()
    assert studio.store.get(ok)["status"] == "done"


def test_delete_removes_files(studio):
    cid = studio.request("", "orbit", "none", "tall", 2, image=photo())
    studio.render_next()
    assert studio.delete(cid) and not studio.video(cid).exists() and not studio.source(cid).exists()
    assert studio.delete(cid) is False


def test_interrupted_render_goes_back_in_the_queue(tmp_path):
    s = Store(tmp_path / "x.db")
    cid = s.add(subject="x", move="orbit", look="none", fmt="tall", seconds=2)
    s.update(cid, status="rendering")
    assert Store(tmp_path / "x.db").get(cid)["status"] == "queued"
