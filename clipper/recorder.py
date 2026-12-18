"""Records a live stream into short pieces on disk, keeping the last few minutes."""
import csv
import shutil
import subprocess
import time
from pathlib import Path

SEGMENT = 4  # seconds per piece


class Recorder:
    def __init__(self, source_args, folder: Path, keep_minutes=4):
        """source_args: ffmpeg input arguments, e.g. ['-i', 'https://.../master.m3u8']."""
        self.source_args, self.dir, self.keep = source_args, Path(folder), keep_minutes * 60
        self.proc, self.started = None, None

    def start(self):
        if self.dir.exists():
            shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True)
        self.started = time.time()
        self.proc = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10",
             *self.source_args,
             "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
             "-f", "segment", "-segment_time", str(SEGMENT), "-reset_timestamps", "1",
             "-segment_list", "list.csv", "-segment_list_type", "csv",
             "seg%06d.ts"],
            cwd=self.dir, stdin=subprocess.DEVNULL)
        return self

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def segments(self):
        """[(path, wall_start, wall_end)] for finished pieces."""
        out, f = [], self.dir / "list.csv"
        if not f.exists():
            return out
        with open(f, newline="") as fh:
            for row in csv.reader(fh):
                if len(row) >= 3 and (self.dir / row[0]).exists():
                    out.append((self.dir / row[0], self.started + float(row[1]), self.started + float(row[2])))
        return out

    def prune(self):
        cutoff = time.time() - self.keep
        for p, _, end in self.segments():
            if end < cutoff:
                p.unlink(missing_ok=True)

    def grab(self, t0, t1, out: Path):
        """Joins the pieces covering wall-clock t0..t1 into one file. Returns (file, offset of t0 in it)."""
        segs = [s for s in self.segments() if s[2] > t0 and s[1] < t1]
        if not segs:
            return None, 0
        lst = out.with_suffix(".txt")
        lst.write_text("".join(f"file '{p.as_posix()}'\n" for p, _, _ in segs))
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat",
                        "-safe", "0", "-i", str(lst), "-c", "copy", str(out)], check=True)
        lst.unlink(missing_ok=True)
        return out, max(0.0, t0 - segs[0][1])

    def stop(self):
        if self.running:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
