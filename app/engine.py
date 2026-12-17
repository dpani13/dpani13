"""Video generation engine.

Runs the open-source LTX-Video model locally on your own graphics card
through Hugging Face `diffusers`. No API key and no per-clip cost.

Two speeds:
- turbo:   a distilled LTX-Video checkpoint that needs only ~8 steps and no
           guidance pass. The video model and decoder stay on the GPU; the
           large text encoder stays in system RAM, and prompt encodings are
           cached, so nothing is shuffled on and off the card between clips.
- quality: the original LTX-Video 0.9.5 at 15-50 steps, offloaded to fit
           smaller cards. Slower, more detail.

Set DRIFTCAM_DEMO=1 to run without a GPU: it renders a simple animated
placeholder clip so you can try the interface.
"""
from __future__ import annotations

import gc
import math
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

MODEL_ID = os.environ.get("DRIFTCAM_MODEL", "Lightricks/LTX-Video-0.9.5")
TURBO_FILE = os.environ.get(
    "DRIFTCAM_TURBO_FILE",
    "https://huggingface.co/Lightricks/LTX-Video/blob/main/ltxv-2b-0.9.8-distilled.safetensors",
)
TURBO_STEPS = int(os.environ.get("DRIFTCAM_TURBO_STEPS", "8"))
DEMO = os.environ.get("DRIFTCAM_DEMO", "0") == "1"

# LTX-Video needs width/height divisible by 32 and frame counts of 8k+1.
ASPECTS = {
    "16:9": (768, 448),
    "9:16": (448, 768),
    "1:1": (576, 576),
    "4:3": (640, 480),
}
PREVIEW_ASPECTS = {
    "16:9": (512, 288),
    "9:16": (288, 512),
    "1:1": (384, 384),
    "4:3": (448, 320),
}
SPEEDS = ("turbo", "quality")
SIZES = ("preview", "full")
FPS = 24
MAX_SECONDS = 60
# Longest piece rendered in one pass (about 4 s, sized to fit 8 GB GPUs); longer videos are chained.
SEGMENT_FRAMES = 97


def frames_for_seconds(seconds: float) -> int:
    n = int(round(seconds * FPS))
    return max(9, (n // 8) * 8 + 1)


def write_mp4(frames: list[np.ndarray], path: Path, fps: int = FPS) -> None:
    import imageio.v2 as imageio

    with imageio.get_writer(str(path), fps=fps, codec="libx264", quality=8,
                            macro_block_size=16) as w:
        for f in frames:
            w.append_data(f)


def _from_pretrained_with_tokenizer_fallback(cls, model_id, **kwargs):
    try:
        return cls.from_pretrained(model_id, **kwargs)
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
        return cls.from_pretrained(model_id, tokenizer=tokenizer, **kwargs)


class Engine:
    def __init__(self) -> None:
        self.demo = DEMO
        self._pipe = None
        self._mode = None
        self._embeds: OrderedDict[str, tuple] = OrderedDict()
        self._lock = threading.Lock()
        self.device_info = "Demo mode (no AI model loaded)" if self.demo else "Not loaded yet"

    # ---------- model loading ----------
    def _unload(self):
        import torch

        self._pipe = None
        self._mode = None
        self._embeds.clear()
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def _load(self, speed: str):
        if self._pipe is not None and self._mode == speed:
            return self._pipe
        import torch
        from diffusers.pipelines.ltx.pipeline_ltx_condition import LTXConditionPipeline

        if not torch.cuda.is_available():
            raise RuntimeError(
                "No NVIDIA GPU found by PyTorch. Install the CUDA build of PyTorch "
                "(see README) or start in demo mode."
            )
        if self._pipe is not None:
            self._unload()  # only one model in memory at a time

        props = torch.cuda.get_device_properties(0)
        vram_gb = props.total_memory / 1024**3
        dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16

        if speed == "turbo":
            from diffusers import LTXVideoTransformer3DModel

            transformer = LTXVideoTransformer3DModel.from_single_file(TURBO_FILE, torch_dtype=dtype)
            pipe = _from_pretrained_with_tokenizer_fallback(
                LTXConditionPipeline, MODEL_ID, transformer=transformer, torch_dtype=dtype)
            # Keep the video model and decoder resident on the GPU. The T5 text
            # encoder (~9 GB) stays on the CPU; its output is tiny and cached.
            pipe.transformer.to("cuda")
            pipe.vae.to("cuda")
            pipe.text_encoder.to("cpu")
            where = "Turbo · model kept on GPU"
        else:
            pipe = _from_pretrained_with_tokenizer_fallback(
                LTXConditionPipeline, MODEL_ID, torch_dtype=dtype)
            if vram_gb >= 22:
                pipe.to("cuda")
                where = "Quality · full GPU"
            else:
                # Moves parts of the model to the GPU only while they're needed.
                pipe.enable_model_cpu_offload()
                where = "Quality · memory-saving offload"
        pipe.vae.enable_tiling()
        self._pipe = pipe
        self._mode = speed
        self.device_info = f"{props.name} · {vram_gb:.0f} GB · {where}"
        return pipe

    def _encode(self, pipe, prompt: str):
        """Encode a prompt on the CPU once and cache the result on the GPU."""
        import torch

        if prompt in self._embeds:
            self._embeds.move_to_end(prompt)
            return self._embeds[prompt]
        with torch.no_grad():
            emb, mask = pipe._get_t5_prompt_embeds(
                prompt=prompt, max_sequence_length=256, device=torch.device("cpu"),
                dtype=pipe.transformer.dtype)
        out = (emb.to("cuda"), mask.to("cuda"))
        self._embeds[prompt] = out
        while len(self._embeds) > 16:
            self._embeds.popitem(last=False)
        return out

    def preload(self, speed: str = "turbo") -> None:
        """Load a model ahead of the first request so it's warm."""
        if self.demo:
            return
        try:
            with self._lock:
                self._load(speed)
        except Exception as e:  # don't crash the server; the first job will report it
            print(f"[driftcam] Preload failed: {e}")

    # ---------- generation ----------
    def generate(self, *, prompt: str, negative_prompt: str, aspect: str,
                 seconds: float, steps: int, seed: int | None,
                 image_path: Path | None, out_path: Path,
                 on_progress: Callable[[float, str], None],
                 speed: str = "turbo", size: str = "preview") -> None:
        table = PREVIEW_ASPECTS if size == "preview" else ASPECTS
        width, height = table.get(aspect, table["16:9"])
        num_frames = frames_for_seconds(seconds)
        with self._lock:
            if self.demo:
                self._demo_clip(prompt, width, height, num_frames, image_path,
                                out_path, on_progress)
                return
            self._real_clip(prompt, negative_prompt, width, height, num_frames,
                            steps, seed, image_path, out_path, on_progress, speed)

    def _real_clip(self, prompt, negative_prompt, width, height, num_frames,
                   steps, seed, image_path, out_path, on_progress, speed):
        """Render one clip, or for long videos a chain of segments.

        Each segment after the first starts from the last frame of the one
        before it, so the shot carries on smoothly. Segments are then joined
        into a single video.
        """
        import torch

        t0 = time.time()
        if self._mode != speed:
            on_progress(0.01, "Loading model (first run downloads it)…")
        pipe = self._load(speed)
        turbo = speed == "turbo"
        if turbo:
            steps = TURBO_STEPS

        if seed is None:
            seed = int(torch.randint(0, 2**31 - 1, (1,)).item())

        # Split into segments the GPU can handle in one go.
        segments = []
        remaining = num_frames
        first = True
        while remaining > 0:
            # Later segments repeat the previous last frame, so they need one extra frame.
            want = remaining if first else remaining + 1
            n = min(want, SEGMENT_FRAMES)
            n = max(9, ((n - 1 + 7) // 8) * 8 + 1)  # round up to 8k+1
            segments.append(n)
            remaining -= n if first else n - 1
            first = False

        start_image = None
        if image_path is not None:
            start_image = _cover_resize(Image.open(image_path).convert("RGB"), width, height)

        if turbo:
            on_progress(0.02, "Reading prompt…")
            prompt_embeds, prompt_mask = self._encode(pipe, prompt)

        all_frames: list[np.ndarray] = []
        total = len(segments)
        for i, n in enumerate(segments):
            label = f"Part {i + 1}/{total} · " if total > 1 else ""
            base = 0.03 + 0.92 * i / total
            span = 0.92 / total

            def cb(_pipe, step, _t, kwargs, base=base, span=span, label=label):
                on_progress(base + span * (step + 1) / steps,
                            f"{label}Rendering step {step + 1}/{steps}")
                return kwargs

            kwargs = dict(
                width=width,
                height=height,
                num_frames=n,
                frame_rate=FPS,
                num_inference_steps=steps,
                callback_on_step_end=cb,
                generator=torch.Generator("cpu").manual_seed(seed + i),
            )
            if turbo:
                # Distilled model: no negative/guidance pass needed.
                kwargs.update(prompt_embeds=prompt_embeds, prompt_attention_mask=prompt_mask,
                              guidance_scale=1.0, decode_timestep=0.05, decode_noise_scale=0.025)
            else:
                kwargs.update(prompt=prompt, negative_prompt=negative_prompt)
            if start_image is not None:
                kwargs["image"] = start_image

            on_progress(base, f"{label}Starting…")
            with torch.no_grad():
                frames = pipe(**kwargs).frames[0]
            arrays = [np.asarray(f.convert("RGB")) for f in frames]
            # Drop the repeated first frame on continuation segments.
            all_frames.extend(arrays if i == 0 else arrays[1:])
            start_image = frames[-1].convert("RGB")

        on_progress(0.97, "Saving video…")
        write_mp4(all_frames, out_path)
        print(f"[driftcam] {speed} {width}x{height} {num_frames}f in {time.time() - t0:.1f}s")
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
