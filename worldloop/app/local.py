"""Renders shots for free with the open LTX-Video model on your own NVIDIA card."""
from __future__ import annotations

import os
import time

import numpy as np

from .render import RenderError

MODEL_ID = os.environ.get("WORLDLOOP_MODEL", "Lightricks/LTX-Video-0.9.5")
TURBO_FILE = os.environ.get(
    "WORLDLOOP_TURBO_FILE",
    "https://huggingface.co/Lightricks/LTX-Video/blob/main/ltxv-2b-0.9.8-distilled.safetensors")
SIZES = {"small": (288, 512), "large": (448, 768)}  # both divisible by 32, as LTX requires
FRAMES, FPS, STEPS = 97, 24, 8


class LocalRenderer:
    demo = False

    def __init__(self, store):
        self.store, self.pipe = store, None

    def ready(self, rid, count):
        pass

    def cleanup(self, rid):
        pass

    def _load(self):
        if self.pipe:
            return self.pipe
        try:
            import torch
            from diffusers import LTXVideoTransformer3DModel
            from diffusers.pipelines.ltx.pipeline_ltx_condition import LTXConditionPipeline
        except ImportError:
            raise RenderError("The video model isn't installed. Close Worldloop and run start.bat again.") from None
        if not torch.cuda.is_available():
            raise RenderError("No NVIDIA graphics card found. Update your NVIDIA driver and restart.")
        t = time.time()
        card = torch.cuda.get_device_properties(0)
        print(f"[worldloop] {card.name}, {card.total_memory / 1024**3:.0f} GB. Loading the video model...")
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
        print(f"[worldloop] Model loaded in {time.time() - t:.0f}s")
        self.pipe = pipe
        return pipe

    def shot(self, rid, i, prompt, seed, on_progress) -> np.ndarray:
        """Return one shot as uint8 frames (n, height, width, 3)."""
        pipe = self._load()
        import torch

        w, h = SIZES[self.store.settings()["local_size"]]
        marks = [time.time()]

        def step(_pipe, n, _t, kwargs):
            if n == STEPS - 1:
                marks.append(time.time())
            on_progress((n + 1) / STEPS)
            return kwargs

        try:
            with torch.no_grad():
                emb, mask = pipe._get_t5_prompt_embeds(
                    prompt=prompt, max_sequence_length=256, device=torch.device("cpu"),
                    dtype=pipe.transformer.dtype)
                marks.append(time.time())
                frames = pipe(prompt_embeds=emb.to("cuda"), prompt_attention_mask=mask.to("cuda"),
                              width=w, height=h, num_frames=FRAMES, frame_rate=FPS,
                              num_inference_steps=STEPS, guidance_scale=1.0,
                              decode_timestep=0.05, decode_noise_scale=0.025,
                              generator=torch.Generator("cpu").manual_seed(seed),
                              callback_on_step_end=step).frames[0]
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            raise RenderError("Your graphics card ran out of memory. Close games and other apps, "
                              "or choose Small under Picture size.") from None
        marks.append(time.time())
        # These numbers show which step to fix if rendering is slow.
        print("[worldloop] Shot {} at {}x{}: ".format(i + 1, w, h) + ", ".join(
            f"{name} {b - a:.0f}s" for name, a, b in zip(("prompt", "video", "decode"), marks, marks[1:])))
        return np.stack([np.asarray(f.convert("RGB")) for f in frames])
