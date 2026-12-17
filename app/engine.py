"""Video generation engine.

Runs the open-source LTX-Video model locally on your own graphics card
through Hugging Face `diffusers`. No API key and no per-clip cost.

Set DRIFTCAM_DEMO=1 to run without a GPU: it renders a simple animated
placeholder clip so you can try the interface.
"""
from __future__ import annotations

import math
import os
import threading
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

MODEL_ID = os.environ.get("DRIFTCAM_MODEL", "Lightricks/LTX-Video-0.9.5")
DEMO = os.environ.get("DRIFTCAM_DEMO", "0") == "1"

# LTX-Video needs width/height divisible by 32 and frame counts of 8k+1.
ASPECTS = {
    "16:9": (768, 448),
    "9:16": (448, 768),
    "1:1": (576, 576),
    "4:3": (640, 480),
}
FPS = 24


def frames_for_seconds(seconds: float) -> int:
    n = int(round(seconds * FPS))
    return max(9, (n // 8) * 8 + 1)


def write_mp4(frames: list[np.ndarray], path: Path, fps: int = FPS) -> None:
    import imageio.v2 as imageio

    with imageio.get_writer(str(path), fps=fps, codec="libx264", quality=8,
                            macro_block_size=16) as w:
        for f in frames:
            w.append_data(f)


class Engine:
    def __init__(self) -> None:
        self.demo = DEMO
        self._pipe = None
        self._lock = threading.Lock()
        self.device_info = "Demo mode (no AI model loaded)" if self.demo else "Not loaded yet"

    # ---------- model loading ----------
    def _load(self):
        if self._pipe is not None:
            return self._pipe
        import torch
        from diffusers.pipelines.ltx.pipeline_ltx_condition import LTXConditionPipeline

        if not torch.cuda.is_available():
            raise RuntimeError(
                "No NVIDIA GPU found by PyTorch. Install the CUDA build of PyTorch "
                "(see README) or start in demo mode."
            )
        props = torch.cuda.get_device_properties(0)
        vram_gb = props.total_memory / 1024**3
        dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16

        try:
            pipe = LTXConditionPipeline.from_pretrained(MODEL_ID, torch_dtype=dtype)
        except (ValueError, ImportError, OSError) as e:
            # Some setups can't convert the model's SentencePiece tokenizer and
            # transformers falls back to a misleading "tiktoken is required" error.
            # T5 v1.1 shares its vocabulary with the original T5, whose repo ships a
            # ready-made tokenizer.json, so load that one instead.
            if "tiktoken" not in str(e) and "SentencePiece" not in str(e):
                raise
            print(f"[driftcam] Tokenizer conversion failed ({e}); using the prebuilt T5 tokenizer.")
            from transformers import T5TokenizerFast

            tokenizer = T5TokenizerFast.from_pretrained("google-t5/t5-base", model_max_length=512)
            pipe = LTXConditionPipeline.from_pretrained(MODEL_ID, tokenizer=tokenizer, torch_dtype=dtype)
        if vram_gb >= 22:
            pipe.to("cuda")
            mode = "full GPU"
        else:
            # Moves parts of the model to the GPU only while they're needed.
            pipe.enable_model_cpu_offload()
            mode = "memory-saving offload"
        pipe.vae.enable_tiling()
        self._pipe = pipe
        self.device_info = f"{props.name} · {vram_gb:.0f} GB · {mode}"
        return pipe

    # ---------- generation ----------
    def generate(self, *, prompt: str, negative_prompt: str, aspect: str,
                 seconds: float, steps: int, seed: int | None,
                 image_path: Path | None, out_path: Path,
                 on_progress: Callable[[float, str], None]) -> None:
        width, height = ASPECTS.get(aspect, ASPECTS["16:9"])
        num_frames = frames_for_seconds(seconds)
        with self._lock:
            if self.demo:
                self._demo_clip(prompt, width, height, num_frames, image_path,
                                out_path, on_progress)
                return
            self._real_clip(prompt, negative_prompt, width, height, num_frames,
                            steps, seed, image_path, out_path, on_progress)

    def _real_clip(self, prompt, negative_prompt, width, height, num_frames,
                   steps, seed, image_path, out_path, on_progress):
        import torch
        from diffusers.utils import export_to_video

        on_progress(0.02, "Loading model (first run downloads ~10 GB)…")
        pipe = self._load()

        def cb(_pipe, step, _t, kwargs):
            on_progress(0.05 + 0.85 * (step + 1) / steps, f"Rendering step {step + 1}/{steps}")
            return kwargs

        kwargs = dict(
            prompt=prompt,
            negative_prompt=negative_prompt,
            width=width,
            height=height,
            num_frames=num_frames,
            frame_rate=FPS,
            num_inference_steps=steps,
            callback_on_step_end=cb,
        )
        if seed is not None:
            kwargs["generator"] = torch.Generator("cpu").manual_seed(seed)
        if image_path is not None:
            img = Image.open(image_path).convert("RGB")
            img = _cover_resize(img, width, height)
            kwargs["image"] = img

        on_progress(0.05, "Starting…")
        frames = pipe(**kwargs).frames[0]
        on_progress(0.95, "Saving video…")
        export_to_video(frames, str(out_path), fps=FPS)
        on_progress(1.0, "Done")

    def _demo_clip(self, prompt, width, height, num_frames, image_path,
                   out_path, on_progress):
        """Placeholder animation: a slow zoom over the uploaded image, or a colour gradient."""
        import time

        width, height = width // 2 * 2, height // 2 * 2
        base = None
        if image_path is not None:
            base = _cover_resize(Image.open(image_path).convert("RGB"), width, height)
        h = abs(hash(prompt)) % 360
        frames = []
        yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
        for i in range(num_frames):
            t = i / max(1, num_frames - 1)
            if base is not None:
                z = 1 + 0.15 * t
                cw, ch = int(width / z), int(height / z)
                x0, y0 = (width - cw) // 2, (height - ch) // 2
                f = np.asarray(base.crop((x0, y0, x0 + cw, y0 + ch)).resize((width, height)))
            else:
                phase = 2 * math.pi * t
                r = 127 + 127 * np.sin(xx / width * 3 + phase + h)
                g = 127 + 127 * np.sin(yy / height * 3 + phase * 1.3 + h / 2)
                b = 127 + 127 * np.sin((xx + yy) / (width + height) * 4 - phase)
                f = np.stack([r, g, b], -1).clip(0, 255).astype(np.uint8)
            frames.append(f)
            if i % 8 == 0:
                on_progress(0.9 * (i + 1) / num_frames, f"Demo frame {i + 1}/{num_frames}")
                time.sleep(0.05)
        write_mp4(frames, out_path)
        on_progress(1.0, "Done")


def _cover_resize(img: Image.Image, width: int, height: int) -> Image.Image:
    """Scale and centre-crop an image to exactly width x height."""
    scale = max(width / img.width, height / img.height)
    nw, nh = math.ceil(img.width * scale), math.ceil(img.height * scale)
    img = img.resize((nw, nh), Image.LANCZOS)
    x0, y0 = (nw - width) // 2, (nh - height) // 2
    return img.crop((x0, y0, x0 + width, y0 + height))
