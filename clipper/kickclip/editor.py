"""Turns buffered stream pieces into finished clips.

For each moment it makes:
  vertical.mp4    9:16 for Shorts / Reels / TikTok, with optional captions
  original.mp4    the same moment in the stream's normal 16:9 shape
  info.json       when it happened, how hyped chat was, what chat said
"""
import collections
import json
import re
import subprocess
import time
from pathlib import Path

from .util import NO_WINDOW, ffmpeg_path, log

_whisper = None
_whisper_failed = False


def run_ffmpeg(args, cwd=None):
    r = subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args],
                       cwd=cwd, capture_output=True, **NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="replace").strip()[-400:])


def make_clip(tag, segments, start, end, spike, out_root, cfg):
    """segments: [(start_time, path)] covering at least start..end (wall clock)."""
    picked = []
    for i, (t, p) in enumerate(segments):
        nxt = segments[i + 1][0] if i + 1 < len(segments) else t + 4
        if nxt > start and t < end:
            picked.append((t, p))
    if not picked:
        raise RuntimeError("the recording doesn't cover that moment (stream may have dropped)")

    stamp = time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(spike["time"]))
    folder = Path(out_root) / tag / stamp
    folder.mkdir(parents=True, exist_ok=True)

    # 1. Join the pieces (no re-encode).
    (folder / "parts.txt").write_text("".join(f"file '{p.resolve().as_posix()}'\n" for _, p in picked))
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", "parts.txt", "-c", "copy", "raw.ts"], cwd=folder)
    offset = max(0.0, start - picked[0][0])
    length = end - max(start, picked[0][0])

    # 2. Captions (optional).
    subs = None
    if cfg["captions"]:
        try:
            subs = write_captions(folder, offset, length, cfg)
        except Exception as e:
            log(tag, f"captions skipped: {e}")

    # 3. Vertical 9:16 version.
    W, H = 1080, 1920
    if cfg["vertical_layout"] == "crop":
        vf = f"[0:v]scale=-2:{H},crop={W}:{H}[v]"
    else:  # "blur": whole frame in the middle, blurred zoomed copy behind it
        z = cfg["vertical_zoom"]
        fw = int(round(W * z / 2) * 2)
        vf = (f"[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H},boxblur=25:3,eq=brightness=-0.08[bg];"
              f"[b]scale={fw}:-2,crop=min(iw\\,{W}):ih[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2[v]")
    encode = ["-c:v", "libx264", "-preset", cfg["encode_preset"], "-crf", "20",
              "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
    base = ["-ss", f"{offset:.2f}", "-t", f"{length:.2f}", "-i", "raw.ts"]
    if subs:
        try:
            run_ffmpeg([*base, "-filter_complex", vf.replace("[v]", "[pre]") + f";[pre]ass={subs}[v]",
                        "-map", "[v]", "-map", "0:a?", *encode, "vertical.mp4"], cwd=folder)
        except RuntimeError as e:
            log(tag, f"couldn't burn in captions ({e.splitlines()[-1][:80]}), saving without")
            subs = None
    if not subs:
        run_ffmpeg([*base, "-filter_complex", vf, "-map", "[v]", "-map", "0:a?", *encode,
                    "vertical.mp4"], cwd=folder)

    # 4. Original shape.
    if cfg["save_original"]:
        run_ffmpeg([*base, "-map", "0:v?", "-map", "0:a?", *encode, "original.mp4"], cwd=folder)

    # 5. Notes for later (titles, picking what to post).
    words = collections.Counter(
        w for s in spike["chat"] for w in re.findall(r"[a-zA-Z']{2,}|[😂🤣💀🔥😭😱🤯]", s.lower()))
    info = {k: v for k, v in spike.items() if k != "first"}
    info.update({"channel": tag, "clip_start": start, "clip_seconds": round(length, 1),
                 "local_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(spike["time"])),
                 "top_chat_words": [w for w, _ in words.most_common(10)],
                 "captions": bool(subs)})
    (folder / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))

    if not cfg["keep_raw"]:
        for f in ("raw.ts", "parts.txt", "audio.wav"):
            (folder / f).unlink(missing_ok=True)
    return folder


# ---------------------------------------------------------------- captions
def _load_whisper(cfg):
    global _whisper, _whisper_failed
    if _whisper or _whisper_failed:
        return _whisper
    try:
        from faster_whisper import WhisperModel
        log("captions", f"loading speech model '{cfg['caption_model']}' (first time downloads it)")
        _whisper = WhisperModel(cfg["caption_model"], device="auto", compute_type="int8")
    except Exception as e:
        _whisper_failed = True
        log("captions", f"captions turned off: speech model unavailable ({e})")
    return _whisper


def _ass_time(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def write_captions(folder, offset, length, cfg):
    model = _load_whisper(cfg)
    if not model:
        return None
    run_ffmpeg(["-ss", f"{offset:.2f}", "-t", f"{length:.2f}", "-i", "raw.ts",
                "-vn", "-ac", "1", "-ar", "16000", "audio.wav"], cwd=folder)
    segs, _ = model.transcribe(str(folder / "audio.wav"), word_timestamps=True,
                               language=cfg["caption_language"] or None, vad_filter=True)
    words = [w for s in segs for w in (s.words or []) if w.word.strip()]
    if not words:
        return None
    # Short punchy chunks of up to 3 words, Shorts style.
    lines, chunk = [], []
    for w in words:
        chunk.append(w)
        if len(chunk) == 3 or re.search(r"[.!?,]$", w.word.strip()):
            lines.append(chunk)
            chunk = []
    if chunk:
        lines.append(chunk)
    events = []
    for i, c in enumerate(lines):
        st = c[0].start
        en = max(c[-1].end, st + 0.3)
        if i + 1 < len(lines):
            en = min(en + 0.25, lines[i + 1][0].start)
        text = " ".join(w.word.strip() for w in c).upper().replace("{", "(").replace("}", ")")
        events.append(f"Dialogue: 0,{_ass_time(st)},{_ass_time(en)},Pop,,0,0,0,,{text}")
    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Pop,Arial Black,92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,7,3,2,60,60,{cfg['caption_height']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(events) + "\n"
    (folder / "captions.ass").write_text(ass, encoding="utf-8")
    return "captions.ass"
