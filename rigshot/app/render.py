"""Renders one clip.

With an NVIDIA graphics card it uses the open LTX-Video model, from words alone or starting
from your picture. RIGSHOT_DEMO=1 needs no graphics card: it applies the camera move to a
flat picture instead, so you can try every control.
"""
from __future__ import annotations

import math
import os
import random
import subprocess
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image, ImageOps

from .moves import FPS, MOVE

MODEL_ID = os.environ.get("RIGSHOT_MODEL", "Lightricks/LTX-Video-0.9.5")
TURBO_FILE = os.environ.get(
    "RIGSHOT_TURBO_FILE",
    "https://huggingface.co/Lightricks/LTX-Video/blob/main/ltxv-2b-0.9.8-distilled.safetensors")
DEMO = os.environ.get("RIGSHOT_DEMO") == "1"


class Renderer:
    def __init__(self, demo: bool = DEMO):
        self.demo, self.pipe = demo, None

    def _load(self):
        if self.pipe:
            return self.pipe
        import torch
        from diffusers import LTXVideoTransformer3DModel
        from diffusers.pipelines.ltx.pipeline_ltx_condition import LTXConditionPipeline

        if not torch.cuda.is_available():
            raise RuntimeError("No NVIDIA graphics card found. Start in demo mode to try the studio.")
        dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        transformer = LTXVideoTransformer3DModel.from_single_file(TURBO_FILE, torch_dtype=dtype)
        kw = dict(transformer=transformer, torch_dtype=dtype)
        try:
            pipe = LTXConditionPipeline.from_pretrained(MODEL_ID, **kw)
        except (ValueError, ImportError, OSError) as e:
            # Some installs can't convert the tokenizer; the original T5 repo has it prebuilt.
            if "tiktoken" not in str(e) and "SentencePiece" not in str(e):
                raise
            from transformers import T5TokenizerFast
            tok = T5TokenizerFast.from_pretrained("google-t5/t5-base", model_max_length=512)
            pipe = LTXConditionPipeline.from_pretrained(MODEL_ID, tokenizer=tok, **kw)
        # The big text encoder stays in system RAM so 8 GB cards can cope.
        pipe.transformer.to("cuda")
        pipe.vae.to("cuda")
        pipe.vae.enable_tiling()
        self.pipe = pipe
        return pipe

    def warm(self):
        """Load the model ahead of the first clip so that clip doesn't wait for it."""
        if not self.demo:
            try:
                self._load()
            except Exception:
                pass  # the first clip reports the problem

    def clip(self, prompt: str, move: str, seed: int, width: int, height: int, frames: int,
             steps: int, image: Optional[Image.Image], on_progress: Callable[[float], None]) -> np.ndarray:
        """Return the clip as uint8 frames (n, height, width, 3)."""
        if self.demo:
            return demo_clip(move, seed, width, height, frames, image, on_progress)
        import torch

        pipe = self._load()
        extra = {}
        if image is not None:
            from diffusers.pipelines.ltx.pipeline_ltx_condition import LTXVideoCondition
            extra["conditions"] = [LTXVideoCondition(image=fit(image, width, height), frame_index=0)]

        def step(_pipe, i, _t, kwargs):
            on_progress((i + 1) / steps)
            return kwargs

        with torch.no_grad():
            emb, mask = pipe._get_t5_prompt_embeds(
                prompt=prompt, max_sequence_length=256, device=torch.device("cpu"),
                dtype=pipe.transformer.dtype)
            out = pipe(prompt_embeds=emb.to("cuda"), prompt_attention_mask=mask.to("cuda"),
                       width=width, height=height, num_frames=frames, frame_rate=FPS,
                       num_inference_steps=steps, guidance_scale=1.0,
                       decode_timestep=0.05, decode_noise_scale=0.025,
                       generator=torch.Generator("cpu").manual_seed(seed),
                       callback_on_step_end=step, **extra).frames[0]
        return np.stack([np.asarray(f.convert("RGB")) for f in out])


def fit(image: Image.Image, width: int, height: int) -> Image.Image:
    """Crop from the centre to the clip's shape, the right way up."""
    image = ImageOps.exif_transpose(image).convert("RGB")
    return ImageOps.fit(image, (width, height), Image.LANCZOS)


def _ease(t: float, kind: str) -> float:
    if kind == "out":
        return 1 - (1 - t) ** 2
    if kind == "in":
        return t ** 2
    if kind == "snap":  # nearly all of the travel in the first third
        return 1 - (1 - min(t / 0.35, 1)) ** 3
    return t


def _scene(seed: int, width: int, height: int) -> Image.Image:
    """Stand-in picture for demo clips made from words alone: dunes under a moon."""
    rng = random.Random(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    top = np.array([rng.randint(20, 90), rng.randint(20, 80), rng.randint(90, 170)], np.float32)
    low = np.array([rng.randint(180, 255), rng.randint(110, 190), rng.randint(130, 200)], np.float32)
    f = top + (low - top) * (yy / height)[..., None]
    d = np.hypot(xx - width * rng.uniform(.3, .7), yy - height * .3)
    r = min(width, height) * .09
    f += (np.clip(1 - (d - r) / 4, 0, 1) * 90 + np.exp(-d / (r * 1.6)) * 60)[..., None]
    for k in range(4):
        edge = height * (.56 + .1 * k) + height * .035 * np.sin(xx / (width * (.2 - .03 * k)) + rng.random() * 6)
        f = np.where((yy > edge)[..., None], top * (.95 - .2 * k), f)
    return Image.fromarray(f.clip(0, 255).astype(np.uint8))


def demo_clip(move, seed, width, height, frames, image, on_progress) -> np.ndarray:
    """Fake the camera move by sliding and scaling a window over a flat picture."""
    d = MOVE[move]["demo"]
    big_w, big_h = width * 2, height * 2
    src = fit(image, big_w, big_h) if image is not None else _scene(seed, big_w, big_h)
    (z0, z1), (x0, x1), (y0, y1) = d.get("zoom", (1, 1)), d.get("x", (0, 0)), d.get("y", (0, 0))
    ease, shake = d.get("ease", "linear"), d.get("shake", 0)
    rng = random.Random(seed)
    ph = [rng.random() * 6.28 for _ in range(4)]
    out = np.empty((frames, height, width, 3), np.uint8)
    for i in range(frames):
        t = i / max(frames - 1, 1)
        e = _ease(t, ease)
        zoom = z0 + (z1 - z0) * e
        cw, ch = big_w / zoom, big_h / zoom
        px, py = x0 + (x1 - x0) * e, y0 + (y1 - y0) * e
        if shake:
            px += shake * .25 * (math.sin(t * 19 + ph[0]) + .5 * math.sin(t * 41 + ph[1]))
            py += shake * .25 * (math.sin(t * 23 + ph[2]) + .5 * math.sin(t * 37 + ph[3]))
        cx = big_w / 2 + max(-1, min(1, px)) * (big_w - cw) / 2
        cy = big_h / 2 + max(-1, min(1, py)) * (big_h - ch) / 2
        box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
        out[i] = np.asarray(src.resize((width, height), Image.BILINEAR, box=box))
        if i % 12 == 0:
            on_progress(i / frames)
    return out


def write_mp4(frames: np.ndarray, out: Path) -> None:
    """Save at twice the rendered size so it holds up on a phone."""
    import imageio_ffmpeg

    h, w = frames.shape[1:3]
    part = out.with_name(out.stem + ".part.mp4")
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
           "-vf", f"scale={w * 2}:{h * 2}:flags=lanczos,format=yuv420p",
           "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-movflags", "+faststart", str(part)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in frames:
            p.stdin.write(f.tobytes())
        p.stdin.close()
    except BrokenPipeError:
        pass
    err = p.stderr.read().decode(errors="replace")
    if p.wait():
        raise RuntimeError("Video export failed: " + err[-400:])
    part.replace(out)
