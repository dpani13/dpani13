"""Decides when something clip-worthy just happened.

Main signal: chat speed. When something big happens, chat floods with
reactions ("LMAO", "W", "NO WAY", laughing emotes). We compare the last few
seconds of chat against the channel's normal speed over the past few minutes,
so a 500-viewer stream and a 50,000-viewer stream both work.

Second signal: loudness. A clip scores higher when the stream audio also
jumps above its usual level (yelling, music drops, explosions).
"""
import collections
import re
import statistics
import threading
import time

HYPE_WORDS = re.compile(
    r"\b(lmao+|lmfao+|lol+|omg+|wtf+|w+|l+|no way|nah+|bro+|crazy|insane|clip|"
    r"holy|yo+|kekw|omegalul|lul+|pog+|poggers|sheesh|ratio|dead|crying|hell nah)\b",
    re.I)
HYPE_SYMBOLS = re.compile(r"(😂|🤣|💀|🔥|😭|😱|🤯|‼|!!!|\?\?\?|\[emote:)")
CLIP_CALL = re.compile(r"\bclip+\s*(it|that|this)?\b", re.I)


def message_weight(text):
    """1 point per message, more if it's a reaction rather than normal talk."""
    w = 1.0
    if HYPE_WORDS.search(text) or HYPE_SYMBOLS.search(text):
        w += 0.5
    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        w += 0.3  # ALL CAPS
    if CLIP_CALL.search(text):
        w += 1.5  # viewers literally asking for a clip
    return w


class HypeDetector:
    def __init__(self, cfg):
        self.window = cfg["spike_window_seconds"]
        self.sensitivity = cfg["sensitivity"]
        self.min_rate = cfg["min_chat_per_second"]
        self.cooldown = cfg["cooldown_seconds"]
        self.warmup = cfg["warmup_seconds"]
        self.lock = threading.Lock()
        self.events = collections.deque()          # (time, weight, text)
        self.rate_history = collections.deque(maxlen=cfg["baseline_seconds"])
        self.audio = collections.deque(maxlen=300)  # (time, mean dB)
        self.started = time.time()
        self.last_trigger = 0.0
        self.peak = None  # spike being tracked: dict

    def add_message(self, text, weight=1.0, now=None):
        now = now or time.time()
        with self.lock:
            self.events.append((now, message_weight(text) * weight, text))

    def add_audio(self, t, mean_db):
        with self.lock:
            self.audio.append((t, mean_db))

    def _audio_boost(self, now):
        if len(self.audio) < 20:
            return 1.0, None
        base = statistics.median(db for _, db in self.audio)
        recent = [db for t, db in self.audio if now - t <= self.window + 4]
        if not recent:
            return 1.0, None
        jump = max(recent) - base
        return (1.0 + min(max(jump - 3, 0), 12) / 12 * 0.6), round(jump, 1)

    def tick(self, now=None):
        """Call once a second. Returns a spike dict when a moment just peaked."""
        now = now or time.time()
        with self.lock:
            while self.events and now - self.events[0][0] > max(self.window, 30):
                self.events.popleft()
            recent = [(t, w, s) for t, w, s in self.events if now - t <= self.window]
            rate = sum(w for _, w, _ in recent) / self.window
            baseline = (statistics.median(self.rate_history)
                        if len(self.rate_history) >= 30 else None)
            # Don't let the spike itself raise the baseline.
            if self.peak is None:
                self.rate_history.append(rate)

            if baseline is None or now - self.started < self.warmup:
                return None
            ratio = rate / max(baseline, 0.2)
            boost, audio_jump = self._audio_boost(now)
            score = ratio * boost
            hot = (score >= self.sensitivity and rate >= self.min_rate
                   and now - self.last_trigger >= self.cooldown)

            if hot:
                # Keep following the spike while it's still climbing so the
                # clip is centred on the real peak, not its first second.
                if self.peak is None or score > self.peak["score"]:
                    self.peak = {"time": now, "score": round(score, 2), "chat_rate": round(rate, 2),
                                 "normal_rate": round(baseline, 2), "audio_jump_db": audio_jump,
                                 "chat": [s for _, _, s in recent][-40:],
                                 "first": self.peak["first"] if self.peak else now}
                if now - self.peak["first"] < 8:
                    return None
            if self.peak is not None and (not hot or now - self.peak["first"] >= 8):
                spike, self.peak = self.peak, None
                self.last_trigger = now
                return spike
            return None
