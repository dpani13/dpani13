"""Keeps the last few minutes of a stream on disk, so a clip can start before the moment."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SEGMENT = 4
KEEP = 240


class Recorder:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        for f in folder.glob("*.ts"):
            f.unlink()  # leftovers from an earlier run
        self.proc = None

    def start(self, url: str):
        self.stop()
        run = int(time.time() * 1000)
        with open(self.folder / "ffmpeg.log", "w") as log:
            self.proc = subprocess.Popen(
                [FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin",
                 *(["-rw_timeout", "20000000"] if url.startswith("http") else []),
                 "-i", url, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
                 "-f", "segment", "-segment_time", str(SEGMENT), "-segment_format", "mpegts",
                 str(self.folder / f"{run}_%07d.ts")], stdout=subprocess.DEVNULL, stderr=log)

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def last_write(self) -> float:
        return max((f.stat().st_mtime for f in self.folder.glob("*.ts")), default=0)

    def error(self) -> str:
        log = self.folder / "ffmpeg.log"
        # Stream addresses are thousands of characters long, so keep only the end.
        return log.read_text(errors="replace").strip()[-200:] if log.exists() else ""

    def stop(self):
        if self.running():
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None

    def prune(self):
        for f in self.folder.glob("*.ts"):
            if f.stat().st_mtime < time.time() - KEEP:
                f.unlink(missing_ok=True)

    def cut(self, start: float, end: float, out: Path) -> bool:
        """Save the footage between two clock times. A segment's file time is when it ended."""
        segs = sorted((f.stat().st_mtime, f) for f in self.folder.glob("*.ts"))
        # Footage from before and after a reconnect doesn't join cleanly; use the run at the end.
        runs = [f.name.split("_")[0] for t, f in segs if t - SEGMENT < end]
        if not runs:
            return False
        segs = [(t, f) for t, f in segs
                if f.name.startswith(runs[-1] + "_") and t > start and t - SEGMENT < end]
        if not segs or segs[-1][0] - segs[0][0] + SEGMENT < 10:
            return False  # too little was recorded to make a clip
        joined = out.with_suffix(".ts")
        with joined.open("wb") as w:
            for _, f in segs:
                w.write(f.read_bytes())
        skip = max(0, start - (segs[0][0] - SEGMENT))
        r = subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-y", "-i", str(joined),
                            # After -i, so it's exact: seeking first can start the picture later than the sound.
                            "-ss", f"{skip:.2f}", "-t", f"{end - start:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                            "-c:a", "aac", "-b:a", "192k", str(out)], capture_output=True, text=True)
        joined.unlink()
        return r.returncode == 0 and out.exists()
