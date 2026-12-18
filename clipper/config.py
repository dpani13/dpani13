"""Settings live in clipper_data/config.json. Anything left out uses the defaults below."""
import copy
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "clipper_data"

DEFAULTS = {
    # Kick channel names, as in kick.com/<name>
    "channels": ["n3on", "stevewilldoit", "fousey"],
    "check_live_every_seconds": 60,

    # How a "moment" is spotted from chat
    "detector": {
        "window_seconds": 8,          # chat speed is measured over this window
        "spike_multiplier": 3.0,      # this many times faster than normal chat
        "min_messages_per_second": 4, # and at least this fast
        "clip_calls": 6,              # or this many people typing "clip" in the window
        "warmup_seconds": 90,         # learn the normal chat speed first
        "cooldown_seconds": 120,      # no second clip right after one
    },

    # Clip length around the moment
    "clip": {
        "seconds_before": 25,
        "seconds_after": 12,
        "buffer_minutes": 4,          # how much of the stream is kept on disk
        "vertical": True,             # 9:16 for Shorts, Reels and TikTok
        "captions": True,             # needs faster-whisper (see CLIPPER.md)
        "whisper_model": "small",
    },

    "title_template": "{streamer} {hook}",
    "hashtags": ["#shorts", "#kick", "#{streamer_tag}", "#clips"],

    # Where to post. Each one is off until you set it up (see CLIPPER.md).
    "max_posts_per_day": 6,
    "youtube": {"enabled": False, "privacy": "public"},
    "instagram": {"enabled": False, "user_id": "", "access_token": "",
                  "graph_host": "graph.instagram.com", "api_version": "v21.0"},
    "tiktok": {"enabled": False, "client_key": "", "client_secret": "",
               "mode": "inbox"},    # "inbox" sends to your TikTok drafts; "direct" posts (needs an audited app)

    # Optional: a Discord webhook that pings you with every clip
    "discord_webhook": "",
}


def _merge(base, extra):
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def load(path=None):
    path = Path(path) if path else DATA / "config.json"
    cfg = copy.deepcopy(DEFAULTS)
    if path.exists():
        _merge(cfg, json.loads(path.read_text(encoding="utf-8")))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
        print(f"Made a settings file at {path}. Edit it, then run again.")
    return cfg
