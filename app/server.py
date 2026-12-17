"""Driftcam local server: a web UI plus a small job queue around the engine."""
from __future__ import annotations

import json
import queue
import threading
import time
import traceback
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles

import os

from .engine import ASPECTS, MAX_SECONDS, SIZES, SPEEDS, Engine
from .presets import CAMERA_PRESETS, DEFAULT_NEGATIVE, STYLE_PRESETS, build_prompt

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
UPLOADS = ROOT / "uploads"
WEB = Path(__file__).resolve().parent / "web"
OUT.mkdir(exist_ok=True)
UPLOADS.mkdir(exist_ok=True)

app = FastAPI(title="Driftcam")
engine = Engine()
jobs: dict[str, dict] = {}
work: "queue.Queue[str]" = queue.Queue()


def _meta_path(job_id: str) -> Path:
    return OUT / f"{job_id}.json"


def _save_meta(job: dict) -> None:
    _meta_path(job["id"]).write_text(json.dumps(job, indent=2))


def _worker() -> None:
    while True:
        job_id = work.get()
        job = jobs[job_id]
        job["status"] = "running"

        def progress(p: float, msg: str) -> None:
            job["progress"] = round(p, 3)
            job["message"] = msg

        try:
            engine.generate(
                prompt=job["full_prompt"],
                negative_prompt=job["negative_prompt"],
                aspect=job["aspect"],
                seconds=job["seconds"],
                steps=job["steps"],
                seed=job["seed"],
                image_path=UPLOADS / job["image"] if job.get("image") else None,
                out_path=OUT / f"{job_id}.mp4",
                on_progress=progress,
                speed=job["speed"],
                size=job["size"],
            )
            job["status"] = "done"
            job["video"] = f"/outputs/{job_id}.mp4"
            job["finished_at"] = time.time()
            _save_meta(job)
        except Exception as e:  # report to UI instead of crashing the worker
            traceback.print_exc()
            job["status"] = "error"
            job["message"] = str(e)
        finally:
            work.task_done()


threading.Thread(target=_worker, daemon=True).start()
if os.environ.get("DRIFTCAM_PRELOAD", "1") == "1":
    # Warm up the Turbo model in the background so the first clip starts right away.
    threading.Thread(target=engine.preload, args=("turbo",), daemon=True).start()


@app.get("/api/config")
def config():
    return {
        "camera": CAMERA_PRESETS,
        "styles": STYLE_PRESETS,
        "aspects": list(ASPECTS.keys()),
        "negative": DEFAULT_NEGATIVE,
        "demo": engine.demo,
        "max_seconds": MAX_SECONDS,
        "device": engine.device_info,
    }


@app.post("/api/generate")
async def generate(
    prompt: str = Form(...),
    camera: str = Form("none"),
    style: str = Form("none"),
    aspect: str = Form("16:9"),
    seconds: float = Form(4.0),
    steps: int = Form(30),
    seed: str = Form(""),
    negative_prompt: str = Form(DEFAULT_NEGATIVE),
    speed: str = Form("turbo"),
    size: str = Form("preview"),
    image: UploadFile | None = File(None),
):
    if not prompt.strip():
        raise HTTPException(400, "Write a prompt first.")
    if speed not in SPEEDS or size not in SIZES:
        raise HTTPException(400, "Unknown speed or size.")
    if aspect not in ASPECTS:
        raise HTTPException(400, "Unknown aspect ratio.")
    seconds = min(max(seconds, 1.0), float(MAX_SECONDS))
    steps = min(max(steps, 8), 60)
    job_id = uuid.uuid4().hex[:12]

    image_name = None
    if image is not None and image.filename:
        suffix = Path(image.filename).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise HTTPException(400, "Upload a PNG, JPG or WEBP image.")
        image_name = f"{job_id}{suffix}"
        (UPLOADS / image_name).write_bytes(await image.read())

    job = {
        "id": job_id,
        "prompt": prompt.strip(),
        "full_prompt": build_prompt(prompt, camera, style),
        "negative_prompt": negative_prompt,
        "camera": camera,
        "style": style,
        "aspect": aspect,
        "seconds": seconds,
        "steps": steps,
        "speed": speed,
        "size": size,
        "seed": int(seed) if seed.strip().lstrip("-").isdigit() else None,
        "image": image_name,
        "status": "queued",
        "progress": 0.0,
        "message": "Waiting in queue…",
        "created_at": time.time(),
    }
    jobs[job_id] = job
    work.put(job_id)
    return job


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    return {**job, "device": engine.device_info}


@app.get("/api/gallery")
def gallery():
    items = []
    for meta in OUT.glob("*.json"):
        try:
            items.append(json.loads(meta.read_text()))
        except Exception:
            continue
    items.sort(key=lambda j: j.get("created_at", 0), reverse=True)
    return items


@app.delete("/api/gallery/{job_id}")
def delete_item(job_id: str):
    if not job_id.isalnum():
        raise HTTPException(400, "Bad id.")
    for p in (OUT / f"{job_id}.mp4", OUT / f"{job_id}.json"):
        p.unlink(missing_ok=True)
    jobs.pop(job_id, None)
    return {"ok": True}


app.mount("/outputs", StaticFiles(directory=OUT), name="outputs")
app.mount("/uploads", StaticFiles(directory=UPLOADS), name="uploads")


app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
