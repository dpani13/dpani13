"""Camera-motion and style presets.

Each preset adds wording to the user's prompt so the open video model
knows how the camera should move or how the shot should look.
"""

CAMERA_PRESETS = [
    {"id": "none", "name": "Free", "icon": "✦", "prompt": ""},
    {"id": "push_in", "name": "Push In", "icon": "⇥",
     "prompt": "The camera slowly pushes in toward the subject in a smooth dolly-in shot."},
    {"id": "pull_out", "name": "Pull Out", "icon": "⇤",
     "prompt": "The camera smoothly pulls back, revealing more of the surroundings."},
    {"id": "orbit", "name": "Orbit", "icon": "↻",
     "prompt": "The camera orbits around the subject in a smooth circular arc."},
    {"id": "crane_up", "name": "Crane Up", "icon": "⤒",
     "prompt": "The camera rises upward in a sweeping crane shot."},
    {"id": "crane_down", "name": "Crane Down", "icon": "⤓",
     "prompt": "The camera descends smoothly from above in a crane shot."},
    {"id": "pan_left", "name": "Pan Left", "icon": "←",
     "prompt": "The camera pans slowly to the left."},
    {"id": "pan_right", "name": "Pan Right", "icon": "→",
     "prompt": "The camera pans slowly to the right."},
    {"id": "tracking", "name": "Tracking", "icon": "⇉",
     "prompt": "The camera tracks alongside the moving subject, keeping it in frame."},
    {"id": "handheld", "name": "Handheld", "icon": "≈",
     "prompt": "Shot on a handheld camera with subtle natural shake."},
    {"id": "fpv", "name": "FPV Dive", "icon": "➶",
     "prompt": "A fast first-person drone flight dives forward through the scene."},
    {"id": "static", "name": "Locked Off", "icon": "■",
     "prompt": "The camera is completely still on a tripod; only the subject moves."},
]

STYLE_PRESETS = [
    {"id": "none", "name": "Natural", "prompt": ""},
    {"id": "cinematic", "name": "Cinematic",
     "prompt": "Cinematic film look, anamorphic lens, shallow depth of field, dramatic lighting, film grain."},
    {"id": "anime", "name": "Anime",
     "prompt": "Hand-drawn anime style, vibrant colors, clean line art."},
    {"id": "product", "name": "Product Ad",
     "prompt": "Clean studio product shot, soft key light, glossy reflections, commercial look."},
    {"id": "vintage", "name": "Vintage 16mm",
     "prompt": "Vintage 16mm film footage, warm faded colors, light leaks, gentle grain."},
    {"id": "noir", "name": "Noir",
     "prompt": "Black and white film noir, hard shadows, high contrast."},
    {"id": "dreamy", "name": "Dreamy",
     "prompt": "Soft dreamy pastel tones, glowing haze, slow motion."},
    {"id": "neon", "name": "Neon Night",
     "prompt": "Neon-lit city night, reflections on wet streets, cyan and magenta glow."},
]

DEFAULT_NEGATIVE = "worst quality, inconsistent motion, blurry, jittery, distorted, watermark, text"

_CAMERA = {p["id"]: p for p in CAMERA_PRESETS}
_STYLE = {p["id"]: p for p in STYLE_PRESETS}


def build_prompt(prompt: str, camera_id: str, style_id: str) -> str:
    parts = [prompt.strip()]
    cam = _CAMERA.get(camera_id)
    sty = _STYLE.get(style_id)
    if cam and cam["prompt"]:
        parts.append(cam["prompt"])
    if sty and sty["prompt"]:
        parts.append(sty["prompt"])
    return " ".join(p for p in parts if p)
