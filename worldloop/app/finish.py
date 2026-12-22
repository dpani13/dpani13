"""Turns raw shots into a finished Reel: crossfades, seamless loop, hook text, ambient sound."""
from __future__ import annotations

import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FADE = 12  # frames
W, H = 1080, 1920


def _blend(a, b):
    t = (np.arange(1, len(a) + 1, dtype=np.float32) / (len(a) + 1))[:, None, None, None]
    return (a * (1 - t) + b * t).astype(np.uint8)


def join_loop(shots: list[np.ndarray], fade: int = FADE) -> np.ndarray:
    """Crossfade the shots together, then the end into the start so it loops with no jump."""
    parts, tail = [shots[0][fade:-fade]], shots[0][-fade:]
    for s in shots[1:]:
        parts += [_blend(tail, s[:fade]), s[fade:-fade]]
        tail = s[-fade:]
    parts.append(_blend(tail, shots[0][:fade]))
    return np.concatenate(parts)


def ambient(seconds: float, seed: int, rate: int = 48000) -> np.ndarray:
    """Original drone-and-wind soundscape. Every tone completes whole cycles, so it loops too."""
    rng = np.random.default_rng(seed)
    n = int(seconds * rate)
    t = np.arange(n) / rate
    root = rng.choice([98.0, 110.0, 123.47, 130.81])
    chord = rng.choice([[1, 1.5, 2, 2.4, 3], [1, 1.5, 2, 2.5, 3], [1, 1.335, 2, 2.67, 3]])
    out = np.zeros((n, 2))
    for ratio in chord:
        for side in (0, 1):
            f = (round(root * ratio * seconds) + side) / seconds
            swell = .6 + .4 * np.sin(2 * np.pi * rng.integers(1, 3) * t / seconds + rng.random() * 6.28)
            out[:, side] += np.sin(2 * np.pi * f * t + rng.random() * 6.28) * swell / ratio
    out /= np.abs(out).max()
    freqs = np.fft.rfftfreq(n, 1 / rate)
    shape = np.where(freqs > 40, 1 / (1 + (freqs / 500) ** 2), 0)
    for side in (0, 1):
        wind = np.fft.irfft(shape * np.exp(2j * np.pi * rng.random(len(freqs))), n)
        out[:, side] += .25 * wind / np.abs(wind).max()
    return (out / np.abs(out).max() * .5 * 32767).astype(np.int16)


def hook_image(text: str, path: Path) -> None:
    """Hook text inside the area Instagram's own buttons don't cover."""
    img = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=76)
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and d.textlength(trial, font=font) > W - 260:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    y = 430
    for ln in lines:
        x = (W - d.textlength(ln, font=font)) / 2
        d.text((x, y), ln, font=font, fill="white", stroke_width=5, stroke_fill=(0, 0, 0, 190))
        y += 96
    img.save(path)


def finish(shots: list[np.ndarray], hook: str, seed: int, out: Path, fps: int = 24) -> None:
    import imageio_ffmpeg

    frames = join_loop(shots)
    seconds = len(frames) / fps
    h, w = frames.shape[1:3]
    part = out.with_name(out.stem + ".part.mp4")
    with tempfile.TemporaryDirectory() as td:
        png, wav = Path(td) / "hook.png", Path(td) / "a.wav"
        hook_image(hook, png)
        with wave.open(str(wav), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(48000)
            f.writeframes(ambient(seconds, seed).tobytes())
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
               "-loop", "1", "-framerate", str(fps), "-t", f"{seconds:.3f}", "-i", str(png),
               "-i", str(wav), "-filter_complex",
               f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}[v];"
               "[1:v]fade=out:st=3:d=0.5:alpha=1[t];"
               "[v][t]overlay=shortest=1:format=auto,format=yuv420p[o]",
               "-map", "[o]", "-map", "2:a", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
               "-maxrate", "12M", "-bufsize", "24M", "-g", str(fps * 2), "-flags", "+cgop",
               "-c:a", "aac", "-b:a", "128k", "-t", f"{seconds:.3f}",
               "-movflags", "+faststart", str(part)]
        with open(Path(td) / "err", "w+") as err:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err)
            try:
                for f in frames:
                    p.stdin.write(f.tobytes())
                p.stdin.close()
            except BrokenPipeError:
                pass
            if p.wait():
                err.seek(0)
                raise RuntimeError("Video export failed: " + err.read()[-400:])
    part.replace(out)
