"""Turns a raw piece of stream into a finished short: vertical, captioned, with a title on top."""
import re
import subprocess
from pathlib import Path

_whisper = None


def transcribe(video: Path, model="small"):
    """Word timings [(start, end, word)] using faster-whisper, or [] if it isn't installed."""
    global _whisper
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return []
    try:
        if _whisper is None:
            print("  loading the captions model (first time downloads it)...")
            _whisper = WhisperModel(model, device="auto", compute_type="int8")
        segs, _ = _whisper.transcribe(str(video), word_timestamps=True, vad_filter=True)
        return [(w.start, w.end, w.word.strip()) for s in segs for w in (s.words or []) if w.word.strip()]
    except Exception as e:
        print(f"  captions skipped: {str(e).splitlines()[0][:200]}")
        return []


def _ts(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def make_ass(path: Path, title, words, duration, w=1080, h=1920):
    """Writes a subtitle file: the title pinned at the top, punchy 3-word captions lower down."""
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Title,Arial,64,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB0000000,1,0,0,0,100,100,0,0,3,14,0,8,60,60,230,1",
        "Style: Cap,Arial,92,&H0000F0FF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,7,3,2,60,60,520,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if title:
        lines.append(f"Dialogue: 0,{_ts(0)},{_ts(duration)},Title,,0,0,0,,{_esc(title)}")
    for i in range(0, len(words), 3):
        chunk = words[i:i + 3]
        end = words[i + 3][0] if i + 3 < len(words) else chunk[-1][1] + 0.3
        text = _esc(" ".join(x[2] for x in chunk).upper())
        lines.append(f"Dialogue: 1,{_ts(chunk[0][0])},{_ts(min(end, chunk[-1][1] + 0.6))},Cap,,0,0,0,,{text}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def render(raw: Path, offset, duration, out: Path, title_for, vertical=True, captions=True, whisper_model="small"):
    """Cuts duration seconds from raw starting at offset and makes the final mp4.
    title_for(transcript) gives the title. Returns (title, transcript)."""
    work = out.parent
    cut = work / (out.stem + "_cut.mp4")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{offset:.2f}", "-i", str(raw),
                    "-t", f"{duration:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "160k", str(cut)], check=True)
    words = transcribe(cut, whisper_model) if captions else []
    transcript = " ".join(x[2] for x in words)
    title = title_for(transcript)
    ass = work / (out.stem + ".ass")
    w, h = (1080, 1920) if vertical else (1920, 1080)
    make_ass(ass, title, words, duration, w, h)
    if vertical:  # blurred copy fills the background, the real picture sits in the middle
        vf = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
              "boxblur=25:3,eq=brightness=-0.12[bg];[b]scale=1080:-2[fg];"
              f"[bg][fg]overlay=(W-w)/2:(H-h)/2,ass={ass.name}[v]")
    else:
        vf = f"[0:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,ass={ass.name}[v]"
    # run inside the clip folder so the subtitle path needs no escaping (Windows drive letters break it)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", cut.name,
                    "-filter_complex", vf, "-map", "[v]", "-map", "0:a?", "-r", "30",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out.name],
                   check=True, cwd=work)
    cut.unlink(missing_ok=True)
    return title, transcript


def hook_from(transcript, top_words):
    """A short title hook: a quote from what was said, otherwise what chat was spamming."""
    t = re.sub(r"\s+", " ", transcript).strip()
    if len(t.split()) >= 4:
        words = t.split()[:9]
        return '"' + " ".join(words).rstrip(",.") + ('..."' if len(t.split()) > 9 else '"')
    if top_words:
        return "had chat spamming " + " ".join(top_words[:2])
    return "moment that broke chat"
