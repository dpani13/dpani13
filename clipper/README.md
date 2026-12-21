# Kick Auto-Clipper

Watches Kick streamers live, spots the big moments, and cuts them into
ready-to-post clips automatically. Free: it runs on your own computer with no
paid services, API keys or subscriptions.

## How it decides what to clip

- **Chat speed.** When something crazy happens, chat floods with "LMAO", "W",
  "NO WAY", 💀 and laughing emotes. The clipper learns each channel's normal
  chat speed and fires when chat suddenly goes several times faster. Reaction
  messages and "clip it" count extra.
- **Loudness.** A spike scores higher when the stream audio also jumps (yelling,
  screaming, music drops).

When a moment fires it keeps **25 s before and 10 s after** the peak.

## What you get

Each clip gets its own folder in `clips/<channel>/<date_time>/`:

| File | What it is |
|---|---|
| `vertical.mp4` | 9:16 1080×1920 for Shorts, Reels and TikTok, with big auto-captions |
| `original.mp4` | the same moment in normal 16:9 |
| `info.json` | when it happened, how hyped chat was, what chat said (useful for titles) |

## Run it (Windows)

1. Install [Python 3.12](https://www.python.org/downloads/release/python-3120/) and tick **Add python.exe to PATH**.
2. Open the `clipper` folder and double-click **`start.bat`**.
   The first run installs everything (a few minutes) and creates `config.json`.
3. Leave the window open. It checks every minute whether your channels are live
   and starts clipping on its own when they are.

To check everything works without waiting for a stream, run `start.bat test`
from a Command Prompt in this folder. It plays a fake stream with a fake chat
explosion for about 2 minutes and should end with `PASSED`.

Linux / macOS: `./start.sh` (or `./start.sh test`).

Your computer has to be on and the window open while the streams are live.
Recording uses very little CPU. Cutting a clip takes roughly 10 to 30 seconds.

## Settings (`config.json`)

| Setting | Default | What it does |
|---|---|---|
| `channels` | `["n3on"]` | Kick channel names (from the URL, e.g. `kick.com/n3on`) |
| `seconds_before` / `seconds_after` | 25 / 10 | how much to keep around the peak |
| `sensitivity` | 2.5 | how many times faster than normal chat must get. Higher means fewer, bigger clips |
| `min_chat_per_second` | 1.5 | ignore spikes in very quiet chats |
| `cooldown_seconds` | 60 | minimum gap between clips on one channel |
| `vertical_layout` | `"blur"` | `"blur"`: whole frame on a blurred background. `"crop"`: fill the screen, cutting the sides |
| `vertical_zoom` | 1.0 | for `blur`: zoom the middle picture in (1.3 = 30% bigger, sides trimmed) |
| `captions` | true | burn in auto-captions (runs on your PC, free) |
| `caption_model` | `"small"` | `"base"` is faster, `"medium"` is more accurate but slower |
| `caption_language` | null | auto-detect, or set e.g. `"en"` |
| `save_original` | true | also save the 16:9 version |
| `max_quality` | 1080 | highest stream quality to record (e.g. 720 to save disk) |

Change a setting, then close the window and start it again.

## Notes

- **Permission:** only post clips of creators who allow it, for example through
  their clipping program. Reposting without permission gets copyright strikes.
- **Chat connection:** the clipper reads Kick's live chat feed. If that fails,
  it reads the chat by checking it every second instead, and says so in the
  window. Both work for spotting spikes.
- The first clip with captions downloads the free speech model (about 500 MB, once).
- Posting to YouTube, Instagram and TikTok comes next. For now, clips are saved
  for you to review and post.

## Files

```
run.py                 starts the clipper
kickclip/main.py       watches channels and runs everything
kickclip/kick.py       Kick channel info and live chat
kickclip/recorder.py   keeps the last few minutes of the stream on disk
kickclip/detector.py   decides when a moment is clip-worthy
kickclip/editor.py     cuts, makes the vertical version, adds captions
kickclip/selftest.py   the fake-stream test
```
