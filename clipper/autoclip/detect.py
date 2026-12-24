"""Finds big moments from chat: when far more people than usual react at once."""
from __future__ import annotations

import re
from collections import Counter, deque
from dataclasses import dataclass
from statistics import median

WINDOW = 10     # seconds of chat compared with normal
BASELINE = 300  # seconds that define "normal"
WARMUP = 90     # seconds needed before "normal" means anything
MAX_RISE = 20   # stop waiting for a higher peak after this long

MOODS = {
    "funny": r"lmao|lmfao|lol+\b|l+u+l+\b|kekw?|omegalul|haha|icant|dead\b|💀|😂|🤣",
    "shock": r"omg|wtf|what\b|wh+at|holy|no way|nah+\b|yo+\b|pog|oh my|insane|crazy|😳|😱|🤯",
    "win": r"^w+\b|\bw+ |goat|huge|lets go+|let's go+|🔥|🐐",
    "loss": r"^l+\b|cooked|ratio|rip\b|oof|sad|😭",
    "clip": r"clip (it|that)|clip\b",
}
MOODS = {k: re.compile(v, re.I) for k, v in MOODS.items()}


def mood(text: str) -> str | None:
    return next((m for m, rx in MOODS.items() if rx.search(text)), None)


@dataclass
class Moment:
    at: float
    score: float
    mood: str


class Detector:
    def __init__(self, sensitivity=2.5, min_chatters=12, cooldown=90):
        self.sensitivity, self.min_chatters, self.cooldown = sensitivity, min_chatters, cooldown
        self.msgs: deque = deque()
        self.levels: deque = deque()
        self.started = self.rise = self.best = None
        self.quiet_until = 0.0

    def add(self, now: float, user: str, text: str):
        self.msgs.append((now, user, text))

    def _level(self) -> float:
        """People reacting in the window. One vote each, so one spammer can't trigger a clip."""
        votes, texts = {}, Counter()
        for _, user, text in self.msgs:
            if text.startswith("!"):
                continue  # bot commands
            if user not in votes:
                texts[text.lower()] += 1
            votes[user] = max(votes.get(user, 0), 1.5 if mood(text) else 1)
        if texts:
            top, n = texts.most_common(1)[0]
            if n > len(votes) / 2 and re.fullmatch(r"[\w#]{1,12}", top) and not mood(top):
                return 0  # a poll or giveaway entry ("1", "2", a keyword), not a reaction
        return sum(votes.values())

    def tick(self, now: float) -> Moment | None:
        """Call about once a second. Returns a moment once its peak has passed."""
        self.started = self.started or now
        while self.msgs and self.msgs[0][0] < now - WINDOW:
            self.msgs.popleft()
        while self.levels and self.levels[0][0] < now - BASELINE:
            self.levels.popleft()
        level = self._level()
        normal = max(median(v for _, v in self.levels), 1) if self.levels else 1
        if self.rise is None:
            self.levels.append((now, level))
            if (now - self.started >= WARMUP and now >= self.quiet_until
                    and len({u for _, u, _ in self.msgs}) >= self.min_chatters
                    and level >= normal * self.sensitivity):
                self.rise, self.best = now, self._moment(now, level / normal)
            return None
        # Mid-spike levels are left out of the baseline, or the next moment would look normal.
        if level / normal > self.best.score:
            self.best = self._moment(now, level / normal)
        if level < self.best.score * normal * .6 or now - self.rise >= MAX_RISE:
            found, self.rise, self.best = self.best, None, None
            self.quiet_until = now + self.cooldown
            return found
        return None

    def _moment(self, now, score) -> Moment:
        moods = Counter(m for _, _, t in self.msgs if (m := mood(t)) and m != "clip")
        return Moment(now, round(score, 2), moods.most_common(1)[0][0] if moods else "shock")
