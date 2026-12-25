"""Voice in (microphone -> speech segments -> text, all on this computer) and voice out."""
import logging
import queue
import re
import threading
from collections import deque

import numpy as np

log = logging.getLogger("sidekick")

RATE = 16000
FRAME = 480  # 30 ms

# Things speech models "hear" in silence or noise.
_PHANTOMS = {"", "you", "thank you", "thanks for watching", "bye", "so", "the", "uh", "um"}


class Segmenter:
    """Cuts a stream of 30 ms microphone frames into utterances, by loudness against the room noise."""

    def __init__(self, start_frames=3, end_frames=25, min_voiced=8, max_frames=1000, preroll=10,
                 min_level=0.008, ratio=3.0):
        self.start_frames, self.end_frames = start_frames, end_frames
        self.min_voiced, self.max_frames = min_voiced, max_frames
        self.min_level, self.ratio = min_level, ratio
        self.noise = min_level / ratio
        self._pre = deque(maxlen=preroll)
        self.reset()

    def reset(self) -> None:
        self.speaking = False
        self._frames: list[np.ndarray] = []
        self._loud = self._quiet = self._voiced = 0
        self._pre.clear()

    def feed(self, frame: np.ndarray):
        """Add one frame. Returns the finished utterance (float32 array) when one ends, else None."""
        level = float(np.sqrt(np.mean(np.square(frame)))) if len(frame) else 0.0
        loud = level > max(self.min_level, self.noise * self.ratio)
        if not self.speaking:
            self._pre.append(frame)
            if loud:
                self._loud += 1
                if self._loud >= self.start_frames:
                    self.speaking = True
                    self._frames = list(self._pre)
                    self._voiced, self._quiet = self._loud, 0
            else:
                self._loud = 0
                self.noise = 0.95 * self.noise + 0.05 * level  # follow the room slowly
            return None
        self._frames.append(frame)
        if loud:
            self._voiced += 1
            self._quiet = 0
        else:
            self._quiet += 1
        if self._quiet >= self.end_frames or len(self._frames) >= self.max_frames:
            audio = np.concatenate(self._frames) if self._voiced >= self.min_voiced else None
            self.reset()
            return audio
        return None


def clean_transcript(text: str) -> str:
    """Tidy a transcript; returns '' for the phantom phrases speech models produce from noise."""
    text = " ".join(text.split())
    if re.sub(r"[^\w\s]", "", text).strip().lower() in _PHANTOMS:
        return ""
    return text


class Transcriber:
    def __init__(self, size: str = "base", language: str = ""):
        self.size, self.language = size, language or None
        self._model = None

    def _load(self, cpu: bool = False):
        from faster_whisper import WhisperModel

        if cpu:
            self._model = WhisperModel(self.size, device="cpu", compute_type="int8")
        else:
            self._model = WhisperModel(self.size, device="auto", compute_type="auto")

    def load(self) -> None:
        try:
            self._load()
        except Exception:
            log.warning("speech model failed on the default device; using the CPU", exc_info=True)
            self._load(cpu=True)

    def _transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self._model.transcribe(
            audio, language=self.language, beam_size=1, vad_filter=True, condition_on_previous_text=False)
        return " ".join(s.text for s in segments if s.no_speech_prob < 0.6)

    def transcribe(self, audio: np.ndarray) -> str:
        if self._model is None:
            self.load()
        try:
            text = self._transcribe(audio)
        except Exception:
            # Typically a graphics card whose libraries are missing: fall back to the CPU for good.
            log.warning("transcription failed; retrying on the CPU", exc_info=True)
            self._load(cpu=True)
            text = self._transcribe(audio)
        return clean_transcript(text)


class Listener:
    """Listens on the default microphone and calls on_text(text) for each thing the user says."""

    def __init__(self, transcriber: Transcriber, on_text, on_state=lambda state: None):
        self.transcriber, self.on_text, self.on_state = transcriber, on_text, on_state
        self.enabled = True      # the user's mic switch
        self.muted = False       # true while Sidekick itself is speaking
        self._frames: queue.Queue = queue.Queue()
        self._segmenter = Segmenter()
        self._stream = None

    def start(self) -> None:
        """Open the microphone. Raises if there is none or the audio packages are missing."""
        import sounddevice as sd

        def callback(indata, frames, time_info, status):
            self._frames.put(indata[:, 0].copy())

        self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=FRAME,
                                      callback=callback)
        self._stream.start()
        threading.Thread(target=self._loop, daemon=True, name="listener").start()

    def _loop(self) -> None:
        try:
            self.transcriber.load()
        except Exception:
            log.exception("could not load the speech model")
            self.on_state("broken")
            return
        self.on_state("ready")
        while True:
            frame = self._frames.get()
            if not self.enabled or self.muted:
                if self._segmenter.speaking:
                    self.on_state("ready")
                self._segmenter.reset()
                continue
            was_speaking = self._segmenter.speaking
            audio = self._segmenter.feed(frame)
            if self._segmenter.speaking and not was_speaking:
                self.on_state("hearing")
            if was_speaking and not self._segmenter.speaking:
                self.on_state("ready")
            if audio is None:
                continue
            try:
                text = self.transcriber.transcribe(audio)
            except Exception:
                log.exception("transcription failed")
                continue
            if text:
                self.on_text(text)


class Speaker:
    """Reads replies aloud with the system voice. Silently does nothing if no voice is available."""

    def __init__(self, on_speaking=lambda speaking: None):
        self.on_speaking = on_speaking
        self._queue: queue.Queue = queue.Queue()
        self._engine = None
        threading.Thread(target=self._loop, daemon=True, name="speaker").start()

    def say(self, text: str) -> None:
        self._queue.put(text)

    def cancel(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        engine = self._engine
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass

    def _loop(self) -> None:
        try:
            import pyttsx3

            self._engine = pyttsx3.init()
            self._engine.setProperty("rate", 185)
        except Exception:
            log.info("no system voice available; replies will only be shown")
            self._engine = None
        while True:
            text = self._queue.get()
            if self._engine is None:
                continue
            self.on_speaking(True)
            try:
                self._engine.say(text)
                self._engine.runAndWait()
            except Exception:
                log.warning("speaking failed", exc_info=True)
            finally:
                self.on_speaking(False)
