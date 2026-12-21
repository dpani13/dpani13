"""Keeps the last few minutes of a live stream on disk as 2-second pieces.

ffmpeg copies the stream (no re-encoding, so it uses almost no CPU) into files
named after the time they started. Old pieces are deleted as new ones arrive,
so disk use stays small no matter how long the stream runs.
"""
import datetime as dt
import re
import subprocess
import threading
import time
from pathlib import Path

from .util import NO_WINDOW, ffmpeg_path, log

NAME_FMT = "%Y%m%d-%H%M%S"


def seg_start(path):
    return dt.datetime.strptime(path.stem, NAME_FMT).timestamp()


class Recorder:
    def __init__(self, tag, buffer_dir, keep_seconds, on_audio=None):
        self.tag = tag
        self.dir = Path(buffer_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.keep = keep_seconds
        self.on_audio = on_audio
        self.proc = None
        self.url = None
        self.stop_event = threading.Event()
        self._measured = set()
        self._locks = 0
        self._lock = threading.Lock()
        for old in self.dir.glob("*.ts"):
            old.unlink(missing_ok=True)

    # ------------------------------------------------------------------ control
    def start(self, url):
        self.url = url
        cmd = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin",
               "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5",
               "-i", url, "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
               "-f", "segment", "-segment_time", "2", "-reset_timestamps", "1",
               "-strftime", "1", str(self.dir / f"{NAME_FMT}.ts")]
        self.errlog = self.dir / "ffmpeg.log"
        with open(self.errlog, "wb") as err:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=err, **NO_WINDOW)
        threading.Thread(target=self._housekeeping, daemon=True).start()
        log(self.tag, "recording started")

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def error_text(self):
        try:
            return self.errlog.read_text(errors="replace").strip()[-300:]
        except Exception:
            return ""
        return ""

    def stop(self):
        self.stop_event.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    # ------------------------------------------------------------------ pieces
    def segments(self):
        """Finished pieces, oldest first, as (start_time, path)."""
        segs = []
        for p in self.dir.glob("*.ts"):
            try:
                segs.append((seg_start(p), p))
            except ValueError:
                pass
        segs.sort()
        return segs[:-1]  # the newest one is still being written

    def hold(self):
        """Stop deleting pieces while a clip is being cut from them."""
        with self._lock:
            self._locks += 1

    def release(self):
        with self._lock:
            self._locks -= 1

    def _housekeeping(self):
        while not self.stop_event.is_set():
            segs = self.segments()
            now = time.time()
            with self._lock:
                held = self._locks > 0
            if not held:
                for t, p in segs:
                    if now - t > self.keep:
                        p.unlink(missing_ok=True)
                        self._measured.discard(p.name)
            if self.on_audio:
                for t, p in segs[-3:]:
                    if p.name not in self._measured:
                        self._measured.add(p.name)
                        db = mean_volume(p)
                        if db is not None:
                            self.on_audio(t, db)
            self.stop_event.wait(1.0)


def mean_volume(path):
    try:
        r = subprocess.run([ffmpeg_path(), "-hide_banner", "-nostdin", "-i", str(path),
                            "-vn", "-af", "volumedetect", "-f", "null", "-"],
                           capture_output=True, timeout=20, **NO_WINDOW)
        m = re.search(rb"mean_volume:\s*(-?[\d.]+) dB", r.stderr)
        return float(m.group(1)) if m else None
    except Exception:
        return None
