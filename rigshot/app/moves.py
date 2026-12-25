"""Camera moves, looks and formats, and how they turn into a prompt."""
from __future__ import annotations

# demo: how the no-graphics-card preview fakes the move on a flat picture.
#   zoom  (start, end)  1.0 shows the whole picture, 2.0 is twice as close
#   x, y  (start, end)  where the camera looks, -1..1 across the spare margin
#   ease  "linear", "out" (settles), "in" (accelerates), "snap" (sudden)
#   shake amount of handheld wobble
MOVES = [
    {"key": "push_in", "name": "Push in", "blurb": "Glides slowly toward the subject",
     "prompt": "The camera pushes in slowly and steadily toward the subject on a dolly, smooth forward motion.",
     "demo": {"zoom": (1.15, 1.6)}},
    {"key": "pull_back", "name": "Pull back", "blurb": "Backs away to reveal the scene",
     "prompt": "The camera pulls back smoothly on a dolly, revealing more and more of the surroundings.",
     "demo": {"zoom": (1.7, 1.1)}},
    {"key": "crash_zoom", "name": "Crash zoom", "blurb": "Snaps in fast, then holds",
     "prompt": "A sudden fast crash zoom rushes toward the subject with motion blur, then holds on a tight close-up.",
     "demo": {"zoom": (1.1, 2.3), "ease": "snap"}},
    {"key": "orbit", "name": "Orbit", "blurb": "Circles around the subject",
     "prompt": "The camera orbits in a smooth arc around the subject, keeping it centred while the background slides past with parallax.",
     "demo": {"zoom": (1.45, 1.45), "x": (-1, 1), "ease": "out"}},
    {"key": "crane_up", "name": "Crane up", "blurb": "Rises above the scene",
     "prompt": "The camera rises on a crane, lifting up and over the scene to a high wide view.",
     "demo": {"zoom": (1.6, 1.2), "y": (1, -1)}},
    {"key": "crane_down", "name": "Crane down", "blurb": "Descends to eye level",
     "prompt": "The camera descends on a crane from high above down to eye level with the subject.",
     "demo": {"zoom": (1.2, 1.6), "y": (-1, 1)}},
    {"key": "slide_left", "name": "Slide left", "blurb": "Tracks sideways to the left",
     "prompt": "The camera tracks sideways to the left on rails, foreground passing quickly and background slowly.",
     "demo": {"zoom": (1.45, 1.45), "x": (1, -1)}},
    {"key": "slide_right", "name": "Slide right", "blurb": "Tracks sideways to the right",
     "prompt": "The camera tracks sideways to the right on rails, foreground passing quickly and background slowly.",
     "demo": {"zoom": (1.45, 1.45), "x": (-1, 1)}},
    {"key": "whip_pan", "name": "Whip pan", "blurb": "Whips across with blur",
     "prompt": "The camera whip-pans rapidly sideways with heavy motion blur and lands on the subject.",
     "demo": {"zoom": (1.5, 1.5), "x": (-1, 0.2), "ease": "snap"}},
    {"key": "handheld", "name": "Handheld", "blurb": "Loose, shaky, documentary",
     "prompt": "Handheld camera with natural shake and small drifting reframes, documentary feel.",
     "demo": {"zoom": (1.3, 1.38), "shake": 1.0}},
    {"key": "vertigo", "name": "Vertigo", "blurb": "Background stretches behind the subject",
     "prompt": "A dolly zoom: the subject stays the same size while the background stretches and warps away behind it.",
     "demo": {"zoom": (1.8, 1.15), "ease": "in"}},
    {"key": "fly_through", "name": "Fly-through", "blurb": "Fast forward flight, like a drone",
     "prompt": "First-person drone shot flying fast and low through the scene, banking gently, continuous forward motion.",
     "demo": {"zoom": (1.1, 2.0), "x": (-0.4, 0.4), "ease": "in"}},
    {"key": "tilt_up", "name": "Tilt up", "blurb": "Tilts from the ground to the sky",
     "prompt": "The camera tilts up slowly from the ground to reveal the full height of the subject.",
     "demo": {"zoom": (1.5, 1.5), "y": (1, -1), "ease": "out"}},
    {"key": "low_track", "name": "Low track", "blurb": "Skims forward near the ground",
     "prompt": "Low-angle tracking shot skimming just above the ground, moving forward toward the subject.",
     "demo": {"zoom": (1.3, 1.7), "y": (0.8, 0.5)}},
    {"key": "locked", "name": "Locked off", "blurb": "Camera stays still, the scene moves",
     "prompt": "Static locked-off camera on a tripod. Only the subject and the environment move.",
     "demo": {"zoom": (1.0, 1.0)}},
]

LOOKS = [
    {"key": "none", "name": "Natural", "prompt": ""},
    {"key": "film", "name": "35mm film", "prompt": "Shot on 35mm film, fine grain, soft halation, natural colour."},
    {"key": "neon", "name": "Neon night", "prompt": "Night scene lit by neon signs, wet reflective surfaces, magenta and cyan glow."},
    {"key": "golden", "name": "Golden hour", "prompt": "Warm low sun, long shadows, glowing rim light, gentle lens flare."},
    {"key": "noir", "name": "Noir", "prompt": "High-contrast black and white, hard shadows, drifting smoke."},
    {"key": "dream", "name": "Dream", "prompt": "Soft pastel colours, hazy diffusion, floating dust in the light."},
    {"key": "doc", "name": "Documentary", "prompt": "Naturalistic available light, muted colours, realistic texture."},
]

# Sizes the video model renders at (each side divisible by 32). Files are saved at twice this.
# "fast" is the smaller size used for quick drafts.
FORMATS = [
    {"key": "tall", "name": "Tall 9:16", "w": 448, "h": 768, "fast": (320, 544)},
    {"key": "wide", "name": "Wide 16:9", "w": 768, "h": 448, "fast": (544, 320)},
    {"key": "square", "name": "Square", "w": 576, "h": 576, "fast": (416, 416)},
]

# Fast drafts are smaller and take fewer passes, so they finish sooner and look rougher.
SPEEDS = [
    {"key": "fast", "name": "Fast draft", "steps": 6},
    {"key": "full", "name": "Full quality", "steps": 8},
]

FPS = 24
# The model needs 8k+1 frames.
LENGTHS = [{"seconds": 2, "frames": 49}, {"seconds": 3, "frames": 73}, {"seconds": 4, "frames": 97}, {"seconds": 5, "frames": 121}]

_by = lambda items: {i["key"]: i for i in items}
MOVE, LOOK, FORMAT, SPEED = _by(MOVES), _by(LOOKS), _by(FORMATS), _by(SPEEDS)
FRAMES = {l["seconds"]: l["frames"] for l in LENGTHS}


def size(fmt: str, speed: str) -> tuple[int, int]:
    f = FORMAT[fmt]
    return f["fast"] if speed == "fast" else (f["w"], f["h"])


def build_prompt(subject: str, move: str, look: str) -> str:
    """One paragraph for the video model: what is in shot, how the camera moves, how it looks."""
    subject = " ".join(subject.split()).rstrip(".")
    parts = [subject + "." if subject else "", MOVE[move]["prompt"], LOOK[look]["prompt"],
             "Cinematic, sharp detail, realistic motion."]
    return " ".join(p for p in parts if p)


def public() -> dict:
    """What the page needs to draw its controls."""
    return {"moves": [{k: m[k] for k in ("key", "name", "blurb")} for m in MOVES],
            "looks": [{k: l[k] for k in ("key", "name")} for l in LOOKS],
            "formats": [{k: f[k] for k in ("key", "name", "w", "h")} for f in FORMATS],
            "speeds": [{k: s[k] for k in ("key", "name")} for s in SPEEDS],
            "lengths": [l["seconds"] for l in LENGTHS]}
