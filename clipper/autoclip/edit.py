"""Turns raw footage into a vertical video with a headline, captions and a credit."""
from __future__ import annotations

import random
import re
import subprocess
from functools import lru_cache
from pathlib import Path

from .record import FFMPEG

HOOKS = {
    "funny": ["{n} had chat crying 😂", "{n} can't be serious 💀", "Chat lost it at {n} 😂"],
    "shock": ["{n} didn't expect this 😳", "Chat couldn't believe this from {n} 🤯", "{n}'s stream got wild 😳"],
    "win": ["Huge W for {n} 🔥", "{n} went crazy for this 🔥", "Chat spammed W for {n} 🔥"],
    "loss": ["{n} took the L 😭", "Chat cooked {n} for this 😭", "Rough moment for {n} 😭"],
}
EMOJI = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")


@lru_cache(1)
def _model(size):
    from faster_whisper import WhisperModel
    return WhisperModel(size, device="cpu", compute_type="int8")


def transcribe(video: Path, size: str) -> list[tuple[float, float, str]]:
    """Every spoken word as (start, end, word)."""
    parts, _ = _model(size).transcribe(str(video), word_timestamps=True, vad_filter=True)
    return [(w.start, w.end, w.word.strip()) for p in parts for w in p.words or []]


def flagged(words, title: str, hold_words) -> str:
    text = " ".join([title] + [w for _, _, w in words]).lower()
    return next((h for h in hold_words if h in text), "")


def write_text(show: str, mood: str, link: str, rng=random) -> tuple[str, str]:
    """A headline and a description. Says only what chat did, never invents what happened."""
    hook = rng.choice(HOOKS[mood]).format(n=show)
    tag = re.sub(r"\W", "", show.lower())
    return hook, f"{hook}\n\nLive: {link}\n\n#{tag} #{tag}clips #streamer #clips #shorts"


def _time(t):
    cs = round(max(t, 0) * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def _clean(text):
    return re.sub(r"\s+", " ", EMOJI.sub("", text).translate(str.maketrans("{}\\", "()/"))).strip()


def subtitles(hook: str, credit: str, words, length: float) -> str:
    lines = [f"Dialogue: 0,{_time(0)},{_time(length)},Hook,,0,0,0,,{_clean(hook)}",
             f"Dialogue: 0,{_time(0)},{_time(length)},Credit,,0,0,0,,{_clean(credit)}"]
    groups = []
    for w in words:
        if groups and len(groups[-1]) < 3 and w[0] - groups[-1][-1][1] < .6:
            groups[-1].append(w)
        else:
            groups.append([w])
    for i, g in enumerate(groups):
        end = g[-1][1] + .25
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0][0])  # never two captions at once
        text = _clean(" ".join(w for _, _, w in g)).upper()
        if text and end > g[0][0]:
            lines.append(f"Dialogue: 0,{_time(g[0][0])},{_time(end)},Caption,,0,0,0,,{text}")
    style = ("Style: {},Arial,{},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
             "-1,0,0,0,100,100,0,0,1,{},0,{},70,70,{},1")
    return "\n".join([
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        style.format("Hook", 76, 6, 8, 290), style.format("Caption", 88, 7, 2, 400),
        style.format("Credit", 40, 3, 2, 310), "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        *lines, ""])


def render(raw: Path, out: Path, hook: str, credit: str, words, length: float, zoom: bool):
    ass = out.with_suffix(".ass")
    ass.write_text(subtitles(hook, credit, words, length), encoding="utf-8")
    crop = "crop='min(iw,ih*4/3)':ih," if zoom else ""
    graph = (f"[0:v]fps=30,split[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
             f"gblur=sigma=12,eq=brightness=-0.12,scale=1080:1920[bg];[b]{crop}scale=1080:-2[fg];"
             f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,ass={ass.name},format=yuv420p[v]")
    # Runs inside the clip's folder: a Windows path (C:\...) would break the filter syntax.
    r = subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-y", "-i", str(raw.resolve()),
                        "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
                        "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "21", "-maxrate", "8M", "-bufsize", "16M", "-c:a", "aac", "-b:a", "160k",
                        "-movflags", "+faststart", out.name], cwd=out.parent, capture_output=True, text=True)
    ass.unlink()
    if r.returncode:
        raise RuntimeError("Editing failed: " + r.stderr.strip()[-300:])
