"""Works out which worlds, moods and camera moves perform, and favours them."""
from __future__ import annotations

import math

from .worlds import DIMENSIONS


def score(m: dict) -> float:
    # Shares and saves count extra: they're stronger signals than a passing view.
    return math.log1p(m.get("views", 0) + 20 * m.get("shares", 0) + 10 * m.get("saved", 0))


def weights(posted: list[dict], now: float) -> dict:
    """1.0 is neutral. Small samples barely move it, and limits keep every option in play."""
    done = [(r["idea"], score(r["metrics"])) for r in posted
            if r["metrics"] and r["posted_at"] and now - r["posted_at"] > 2 * 86400]
    if len(done) < 6:
        return {}
    mean = sum(s for _, s in done) / len(done)
    out = {}
    for dim, options in DIMENSIONS.items():
        out[dim] = {}
        for key in options:
            s = [x - mean for idea, x in done if idea[dim] == key]
            if s:
                w = math.exp(sum(s) / (len(s) + 3))
                out[dim][key] = round(min(max(w, 0.4), 2.5), 2)
    return out
