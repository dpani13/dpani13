"""Renders shots with the open LTX-Video model on your own graphics card.

WORLDLOOP_DEMO=1 draws simple placeholder shots instead, with no GPU needed.
"""
from __future__ import annotations

import math
import os
import random
from typing import Callable

import numpy as np

MODEL_ID = os.environ.get("WORLDLOOP_MODEL", "Lightricks/LTX-Video-0.9.5")
TURBO_FILE = os.environ.get(
    "WORLDLOOP_TURBO_FILE",
    "https://huggingface.co/Lightricks/LTX-Video/blob/main/ltxv-2b-0.9.8-distilled.safetensors")
DEMO = os.environ.get("WORLDLOOP_DEMO") == "1"
WIDTH, HEIGHT, FPS = 448, 768, 24
FRAMES = 97  # about 4 s; LTX needs 8k+1 frames
STEPS = 8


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
            raise RuntimeError("No NVIDIA graphics card found. Start in demo mode to try the app.")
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

    def shot(self, prompt: str, seed: int, on_progress: Callable[[float], None]) -> np.ndarray:
        """Return one shot as uint8 frames (n, HEIGHT, WIDTH, 3)."""
        if self.demo:
            return _demo_shot(seed, on_progress)
        import torch

        pipe = self._load()

        def step(_pipe, i, _t, kwargs):
            on_progress((i + 1) / STEPS)
            return kwargs

        with torch.no_grad():
            emb, mask = pipe._get_t5_prompt_embeds(
                prompt=prompt, max_sequence_length=256, device=torch.device("cpu"),
                dtype=pipe.transformer.dtype)
            frames = pipe(prompt_embeds=emb.to("cuda"), prompt_attention_mask=mask.to("cuda"),
                          width=WIDTH, height=HEIGHT, num_frames=FRAMES, frame_rate=FPS,
                          num_inference_steps=STEPS, guidance_scale=1.0,
                          decode_timestep=0.05, decode_noise_scale=0.025,
                          generator=torch.Generator("cpu").manual_seed(seed),
                          callback_on_step_end=step).frames[0]
        return np.stack([np.asarray(f.convert("RGB")) for f in frames])


def _demo_shot(seed, on_progress):
    """Placeholder: layered dunes under a moving moon."""
    rng = random.Random(seed)
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    top = np.array([rng.randint(20, 90), rng.randint(20, 80), rng.randint(90, 170)], np.float32)
    low = np.array([rng.randint(180, 255), rng.randint(110, 190), rng.randint(130, 200)], np.float32)
    sky = top + (low - top) * (yy / HEIGHT)[..., None]
    phases = [rng.random() * 6 for _ in range(4)]
    out = np.empty((FRAMES, HEIGHT, WIDTH, 3), np.uint8)
    for i in range(FRAMES):
        t = i / FRAMES
        f = sky.copy()
        d = np.hypot(xx - WIDTH * (.35 + .3 * t), yy - HEIGHT * .33)
        f += (np.clip(1 - (d - 85) / 4, 0, 1) * 90 + np.exp(-d / 130) * 60)[..., None]
        for k, ph in enumerate(phases):
            edge = HEIGHT * (.58 + .1 * k) + 26 * np.sin(xx / (90 - 12 * k) + ph + t * (1 + k))
            f = np.where((yy > edge)[..., None], top * (.95 - .2 * k), f)
        out[i] = f.clip(0, 255)
        if i % 16 == 0:
            on_progress(i / FRAMES)
    return out


def quality_warning(frames: np.ndarray) -> str:
    """Catch obviously broken renders. It can't judge taste; that's what review is for."""
    small = frames[::6, ::8, ::8].astype(np.float32)
    motion = np.abs(np.diff(small, axis=0)).mean(axis=(1, 2, 3))
    if small.mean() < 14:
        return "Very dark"
    if small.std(axis=(1, 2, 3)).min() < 6:
        return "Contains a nearly blank frame"
    if motion.mean() < 0.4:
        return "Almost no movement"
    if math.isnan(motion.max()) or motion.max() > 70:
        return "Heavy flicker"
    return ""
