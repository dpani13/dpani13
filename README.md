# Driftcam

A free, local AI video studio. Type a prompt (or drop in a photo), pick a camera
move and a look, and Driftcam renders a short clip **on your own graphics card**.
No API keys, no subscriptions, no per-clip cost.

It runs the open-source [LTX-Video](https://huggingface.co/Lightricks/LTX-Video-0.9.5)
model through Hugging Face `diffusers`.

## Features

- **Text → Video** and **Image → Video** (animate a photo)
- **12 camera moves**: push in, pull out, orbit, crane up/down, pans, tracking, handheld, FPV dive, locked off
- **8 looks**: cinematic, anime, product ad, vintage 16mm, noir, dreamy, neon night
- 16:9, 9:16, 1:1 and 4:3 shapes, 2 seconds up to 1 minute. Videos longer than 4 s are made in parts that each continue from the last frame of the one before, then joined.
- Gallery of everything you've made, with download and delete
- Live progress bar while it renders
- **Turbo** (default): a distilled 8-step model kept loaded on your GPU, plus a smaller **Preview** size, for fast drafts. Switch to **Quality** and **Full** size for final renders.

## What you need

- An NVIDIA graphics card. 12 GB of video memory or more is recommended (RTX 3060 12GB, 4070, 4080, 4090, 5080, 5090…).
  Cards with less than 22 GB use a memory-saving mode automatically; it's a bit slower.
- [Python 3.12](https://www.python.org/downloads/release/python-3120/). Newer versions such as 3.14/3.15 may not have GPU builds of PyTorch yet. On Windows `start.bat` picks 3.12, 3.13 or 3.11 automatically if installed.
- About 15 GB of free disk space (the model downloads once, ~10 GB)
- Up-to-date NVIDIA drivers

## Run it

**Windows:** download this repository (green **Code** button → **Download ZIP**), unzip it, and double-click `start.bat`.

**Linux / macOS:** `./start.sh`

The first launch installs everything, and your first clip downloads the model,
so expect it to take a while. After that, `http://localhost:8000` opens in your browser.

Want to try the interface without a GPU? Run `start.bat demo` (or `./start.sh demo`).
It makes colourful placeholder clips instead of AI video.

## Tips

- Describe the scene like a film shot: subject, action, setting, lighting. Longer, specific prompts work best.
- Start with 4 seconds and 30 quality steps. On a 4090 a clip takes roughly a minute; slower cards take longer.
- Set a **seed** under Advanced to repeat a result and tweak the prompt.
- Use a different model by setting `DRIFTCAM_MODEL` to another LTX-Video repo in diffusers format.

## Where files go

Finished clips are saved in `outputs/`, uploaded photos in `uploads/`.

## Project layout

```
app/server.py    web server and job queue (FastAPI)
app/engine.py    loads the model and renders clips
app/presets.py   camera moves and looks
app/web/         the interface (HTML/CSS/JS)
```

## Website

A landing page for Driftcam lives in `docs/index.html`. It is a single static
file with no build step: open it in a browser, or turn on GitHub Pages
(Settings → Pages → deploy from the `docs` folder) to host it.
