"""--test: a fake live stream and fake chat with one big hype moment.

Checks that ffmpeg, recording, spike detection and clip cutting all work on
this computer without waiting for a real streamer to go live.
"""
import functools
import http.server
import random
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .util import NO_WINDOW, ffmpeg_path, log

SPIKE_AT = 75  # seconds into the test


class FakeChat(threading.Thread):
    def __init__(self, on_message):
        super().__init__(daemon=True)
        self.on_message = on_message
        self.stop_event = threading.Event()
        self.t0 = time.time()

    def stop(self):
        self.stop_event.set()

    def run(self):
        normal = ["anyone know the song", "hi chat", "what game is this", "lol", "true",
                  "bro is cooking", "when giveaway", "first time here"]
        hype = ["LMAOOOO", "NO WAY 💀💀", "CLIP IT", "W W W W", "😂😂😂", "BROOOO",
                "HELL NAH", "[emote:37226:KEKW]", "OMG", "clip that"]
        while not self.stop_event.is_set():
            t = time.time() - self.t0
            spiking = SPIKE_AT <= t < SPIKE_AT + 7
            rate = 14 if spiking else 2
            if random.random() < rate / 10:
                self.on_message(random.choice(hype if spiking else normal), 1.0)
            self.stop_event.wait(0.1)


def run_test(root, data_dir):
    from .main import DEFAULTS, ChannelWatcher, ClipQueue

    stream_dir = Path(data_dir) / "teststream"
    shutil.rmtree(stream_dir, ignore_errors=True)
    stream_dir.mkdir(parents=True)
    out = Path(root) / "clips"

    log("test", "starting a fake live stream (about 2 minutes)...")
    # Coloured test picture with a ticking clock and a tone that gets loud at the spike.
    gen = subprocess.Popen([
        ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-re",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=44100",
        "-af", f"volume='if(between(t,{SPIKE_AT - 4},{SPIKE_AT + 6}),1.0,0.05)':eval=frame",
        "-c:v", "libx264", "-preset", "ultrafast", "-g", "60", "-c:a", "aac",
        "-f", "hls", "-hls_time", "2", "-hls_list_size", "10", "-hls_flags", "delete_segments",
        str(stream_dir / "live.m3u8")], **NO_WINDOW)

    handler = functools.partial(_QuietHandler, directory=str(stream_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/live.m3u8"
    for _ in range(30):
        if (stream_dir / "live.m3u8").exists():
            break
        time.sleep(1)

    cfg = {**DEFAULTS, "warmup_seconds": 45, "captions": False, "clips_folder": "clips",
           "encode_preset": "ultrafast"}
    clips = ClipQueue(cfg)
    before = set(out.glob("selftest/*")) if out.exists() else set()
    watcher = ChannelWatcher("selftest", cfg, clips, data_dir)
    try:
        watcher.watch({"playback_url": url}, fake_chat=FakeChat,
                      test_until=time.time() + SPIKE_AT + 40)
    finally:
        gen.terminate()
        server.shutdown()
    made = [p for p in out.glob("selftest/*") if p not in before and (p / "vertical.mp4").exists()]
    if made:
        log("test", f"PASSED - clip made: {made[-1]}")
        return 0
    log("test", "FAILED - no clip was made (see messages above)")
    return 1


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass
