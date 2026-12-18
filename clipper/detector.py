"""Spots hype moments from how fast chat is moving."""
import re
import time
from collections import Counter, deque

HYPE = re.compile(r"\b(clip|clip it|w+|l+|lmao+|lmfao|omg+|wtf|bro+|nah+|dead|crazy|insane|kekw|omegalul|lul|💀|😂|🤣|😭)\b|💀|😂|🤣|😭", re.I)
CLIP = re.compile(r"\bclip(?:\s*it|\s*that|ped)?\b", re.I)
WORD = re.compile(r"[A-Za-z']{2,}|[\U0001F300-\U0001FAFF]")
STOP = set("the a an and or to of is it in on that this i you he she we they was be im its for with my me at so".split())


class Detector:
    def __init__(self, cfg, now=time.time):
        self.cfg, self.now = cfg, now
        self.msgs = deque()           # (time, text)
        self.start = now()
        self.baseline = None          # normal messages per second
        self.last_fire = 0.0

    def add(self, text, t=None):
        self.msgs.append((t if t is not None else self.now(), text))

    def check(self):
        """Call about once a second. Returns a moment dict when chat spikes, else None."""
        c, t = self.cfg, self.now()
        win = c["window_seconds"]
        while self.msgs and self.msgs[0][0] < t - win:
            self.msgs.popleft()
        rate = len(self.msgs) / win
        clip_calls = sum(1 for _, m in self.msgs if CLIP.search(m))
        hype = sum(1 for _, m in self.msgs if HYPE.search(m))

        base = self.baseline if self.baseline is not None else rate
        spiking = (rate >= c["min_messages_per_second"] and rate >= base * c["spike_multiplier"]
                   and hype >= len(self.msgs) * 0.25) or clip_calls >= c["clip_calls"]
        if not spiking:  # only learn "normal" from normal chat: quickly at first, then a ~5 minute average
            a = 0.1 if t - self.start < c["warmup_seconds"] else 0.003
            self.baseline = rate if self.baseline is None else self.baseline * (1 - a) + rate * a

        if (spiking and t - self.start >= c["warmup_seconds"]
                and t - self.last_fire >= c["cooldown_seconds"]):
            self.last_fire = t
            return {"time": t, "rate": round(rate, 1), "baseline": round(base, 2),
                    "clip_calls": clip_calls, "top_words": self.top_words()}
        return None

    def top_words(self, n=3):
        words = Counter()
        for _, m in self.msgs:
            for w in set(WORD.findall(m)):
                if w.lower() not in STOP:
                    words[w.upper() if len(w) <= 4 else w] += 1
        return [w for w, _ in words.most_common(n)]
