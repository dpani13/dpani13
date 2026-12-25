"""Ears and mouth. Speech is turned into text on this computer; no audio is sent anywhere."""
from __future__ import annotations

import queue
import threading

import numpy as np

RATE = 16000


class Ears:
    def __init__(self, size="base.en"):
        self.size, self.model = size, None
        self.stream, self.parts = None, []

    def load(self):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(self.size, device="cpu", compute_type="int8")

    def start(self):
        import sounddevice as sd
        self.parts = []
        self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                     callback=lambda data, *_: self.parts.append(data.copy()))
        self.stream.start()

    def finish(self) -> str:
        if not self.stream:
            return ""
        self.stream.stop()
        self.stream.close()
        self.stream = None
        audio = np.concatenate(self.parts)[:, 0] if self.parts else np.zeros(0, "float32")
        if len(audio) < RATE * .3 or self.model is None:
            return ""
        parts, _ = self.model.transcribe(audio, vad_filter=True, beam_size=1)
        return " ".join(p.text.strip() for p in parts).strip()


class Mouth:
    """Speaks in its own thread, because the speech engine blocks until it's finished."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.hush = threading.Event()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        import pyttsx3
        while True:
            text = self.q.get()
            self.hush.clear()
            try:
                engine = pyttsx3.init()
                engine.connect("started-word", lambda *a, **k: engine.stop() if self.hush.is_set() else None)
                engine.say(text)
                engine.runAndWait()
            except Exception as e:
                print(f"Couldn't speak: {e}")

    def say(self, text):
        self.q.put(text)

    def quiet(self):
        self.hush.set()
        while not self.q.empty():
            self.q.get_nowait()
