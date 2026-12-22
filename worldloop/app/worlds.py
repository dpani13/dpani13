"""Writes original Reel ideas: a surreal world, three shots, a hook and a caption.

Ideas are combined from the lists below, so nothing is copied from other
creators. `weights` (from learn.py) tilts the choice toward what has performed.
"""
from __future__ import annotations

import random

# id: (name, setting, [shots], [hooks])
WORLDS = {
    "ocean_sky": ("Ocean in the sky", "an upside-down ocean hanging in the sky above a quiet valley", [
        "vast waves roll across the ceiling of the sky, light rippling down over green hills",
        "a glowing whale swims slowly through the clouds beneath the hanging sea",
        "a thin waterfall falls upward from a lake into the ocean overhead"],
        ["What if the ocean was above us?", "The tide comes in from the sky here"]),
    "stairs": ("Endless staircases", "an impossible city made only of white marble staircases", [
        "stairways fold and loop over each other into the distance, birds drifting between them",
        "a single staircase spirals up through a layer of soft clouds",
        "marble steps slowly rise out of still, mirror-like water"],
        ["Every staircase leads back here", "Would you climb to the top?"]),
    "glass_forest": ("Glass forest", "a forest where every tree is made of translucent coloured glass", [
        "sunbeams pass through giant glass trunks and scatter rainbows across the moss",
        "glass leaves drift down slowly and chime against each other",
        "a shallow stream flows between glowing glass roots"],
        ["A forest made entirely of glass", "Imagine the sound of the wind here"]),
    "moon_harbor": ("Moon harbour", "a small harbour where a gigantic moon rests on the water", [
        "wooden boats bob gently in front of an enormous glowing moon touching the sea",
        "silver light spreads over the ripples as the huge moon slowly turns",
        "lanterns sway on an empty pier facing the colossal moon"],
        ["The night the moon came down to rest", "You wake up here. What do you do first?"]),
    "cloud_train": ("Cloud railway", "a railway that runs across the top of a sea of clouds", [
        "a vintage train glides over rails floating on golden clouds",
        "an empty station platform floats in the sky while clouds roll past",
        "train tracks curve toward a distant floating mountain"],
        ["Next stop: nowhere on any map", "Where would you get off?"]),
    "flower_giants": ("Giant flowers", "a valley of flowers as tall as skyscrapers", [
        "colossal poppies sway over a tiny cottage with glowing windows",
        "golden pollen floats like lanterns between towering stems",
        "a huge flower slowly opens and warm light pours out"],
        ["Flowers taller than skyscrapers", "Would you live under these?"]),
    "library": ("Drowned library", "a grand ancient library flooded with crystal clear water", [
        "sunlight falls through tall windows onto flooded aisles of bookshelves",
        "open books drift through the water like slow jellyfish",
        "koi fish glide between carved wooden shelves"],
        ["The library beneath the lake", "Which book would you open first?"]),
    "desert_doors": ("Desert of doors", "an endless desert filled with freestanding doors", [
        "hundreds of coloured doors stand on rippling dunes as sand blows past",
        "one door opens slowly onto a bright blue ocean",
        "a glowing doorway stands alone on the crest of a dune"],
        ["Pick a door. You can't come back.", "Only one of these doors leads home"]),
    "floating_islands": ("Floating islands", "a chain of floating islands above a misty abyss", [
        "waterfalls pour from drifting islands and dissolve into mist",
        "a tiny house with a warm light sits on a small floating rock",
        "rope bridges sway gently between floating gardens"],
        ["Rent here is free. The catch? No way down.", "Would you stay for one year?"]),
    "crystal_cave": ("Living cave", "an immense cave filled with glowing crystals that breathe with light", [
        "giant violet crystals pulse softly around an underground lake",
        "glowing spores rise slowly past towering crystal pillars",
        "blue light travels through the crystal walls like a heartbeat"],
        ["This cave is breathing", "Watch the walls closely"]),
    "pool_rooms": ("Dream pools", "a silent maze of pastel tiled rooms and turquoise pools", [
        "soft daylight falls into an empty tiled hall filled with still turquoise water",
        "gentle ripples reflect on curved pastel walls and archways",
        "a tiled corridor of shallow water leads toward a bright opening"],
        ["You've been here in a dream", "Why does this place feel familiar?"]),
    "clockwork": ("Clockwork sky", "a sky filled with enormous slow golden gears above an old city", [
        "vast golden gears turn behind the clouds over rooftops",
        "a colossal pendulum swings slowly through the evening mist",
        "sunset light glints on interlocking rings in the sky"],
        ["What happens when it stops?", "Somebody has to wind the sky"]),
}
MOODS = {
    "golden": "warm golden hour light, long shadows, drifting haze",
    "blue": "deep blue twilight, soft glowing highlights, quiet atmosphere",
    "pastel": "pastel pink and lavender dawn, delicate mist",
    "storm": "dramatic storm light, dark clouds with bright breaks of sun",
    "starlit": "clear starry night, luminous details, gentle moonlight",
}
CAMERAS = {
    "push": "The camera slowly glides forward in one smooth continuous move.",
    "rise": "The camera rises slowly, revealing the scale of the place.",
    "orbit": "The camera drifts sideways in a slow, smooth arc.",
    "still": "The camera is still; only the scene itself moves.",
}
LOOK = ("Surreal dreamlike environment, photorealistic detail, immense scale, "
        "cinematic composition, no people, no text.")
TAGS = ["#surrealart", "#aiart", "#dreamscape", "#aivideo", "#liminalspaces", "#fantasyworlds"]
ENDINGS = ["Would you stay or leave?", "Where should we go next?",
           "Name this place in one word.", "Who would you bring here?",
           "Save this for your next daydream."]

DIMENSIONS = {"world": WORLDS, "mood": MOODS, "camera": CAMERAS}


def _pick(rng, options, weights):
    keys = list(options)
    return rng.choices(keys, [weights.get(k, 1.0) for k in keys])[0]


def new_idea(recent: list[dict] | None = None, weights: dict | None = None,
             rng: random.Random | None = None) -> dict:
    """Make an idea, avoiding the last few worlds and any recent exact repeat."""
    rng = rng or random.Random()
    recent, weights = recent or [], weights or {}
    used = {(r["world"], r["mood"], r["hook"]) for r in recent}
    last_worlds = {r["world"] for r in recent[:4]}
    choices = {k: v for k, v in WORLDS.items() if k not in last_worlds}
    for _ in range(50):
        world = _pick(rng, choices, weights.get("world", {}))
        mood = _pick(rng, MOODS, weights.get("mood", {}))
        camera = _pick(rng, CAMERAS, weights.get("camera", {}))
        name, setting, shots, hooks = WORLDS[world]
        hook = rng.choice(hooks)
        if (world, mood, hook) not in used:
            break
    shots = rng.sample(shots, len(shots))
    prompts = [f"In {setting}, {s}. {MOODS[mood]}. {CAMERAS[camera]} {LOOK}" for s in shots]
    caption = (f"{hook}\n\n{name}. {rng.choice(ENDINGS)}\n\n"
               f"Made with AI.\n\n{' '.join(rng.sample(TAGS, 4))}")
    return {"world": world, "mood": mood, "camera": camera, "title": name, "hook": hook,
            "caption": caption, "prompts": prompts, "seed": rng.randrange(2**31 - 100)}
