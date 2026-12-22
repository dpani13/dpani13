# Worldloop

Makes original "surreal AI worlds" Reels and posts them to your Instagram on a schedule.

Each Reel is about 10 seconds, 1080×1920: three AI-rendered shots of one impossible place,
a text hook, an original ambient soundtrack, and an ending that loops into the start.

It can't promise followers or income. It makes consistent, original posting cheap.

## What it costs

Shots are made by Google's Veo 3.1 Lite through [fal.ai](https://fal.ai), which charges by the second.
Prices below are from [fal's model page](https://fal.ai/models/fal-ai/veo3.1/lite) in December 2026;
check them before you add money.

| Quality | Per Reel | One a day for 30 days |
|---|---|---|
| 720p (default) | about $0.36 | about $11 |
| 1080p | about $0.60 | about $18 |

Rejected Reels cost the same as posted ones.

Worldloop stops paying for shots at your **monthly spending limit** ($15 to begin with). That total is
its own estimate, so also turn off automatic top-up at fal.ai and keep only a small balance there.
If fal changes its prices, update `PRICES` in `app/render.py`.

## Start it

You need any PC with [Python 3.11 or newer](https://www.python.org/downloads/). No graphics card required.

1. Create a fal.ai account, add a small balance, and create an API key.
2. Copy `.env.example` to `.env` and paste the key after `FAL_KEY=`.
3. Double-click `start.bat` (Windows) or run `./start.sh` (Linux, macOS), then open http://localhost:8001.

`start.bat demo` or `./start.sh demo` shows the app for free, with placeholder pictures that never post.

Press **Make a Reel** and judge a few results before connecting Instagram. The PC must be on when
Reels are made and posted.

## Connect Instagram (once)

1. Create the Instagram account and switch it to a **Professional** account (Creator or Business).
2. At [developers.facebook.com](https://developers.facebook.com), create an app and add the
   **Instagram** product with **Instagram login**.
3. Add your Instagram account to the app and accept any invitation it sends. Allow
   `instagram_business_basic`, `instagram_business_content_publish` and
   `instagram_business_manage_insights`.
4. Generate an access token for the account in the app dashboard.
5. Paste the token into `.env` after `INSTAGRAM_TOKEN=`.
6. Press **Test connection**.

Meta moves these screens around, so names may differ slightly. Keep the token private:
it can post to your account. Worldloop renews it weekly while it is running; if it's off for
60 days, generate a new one.

## Autopilot

- **Keep making Reels** tops up the queue.
- **Post on a schedule** publishes the oldest approved Reel at each time you list. If the PC was
  off for more than an hour past a slot, that slot is skipped.
- **Wait for my approval** is on by default. With it off, Reels post without anyone watching them,
  except ones flagged as dark, blank, frozen or flickering.

Every post is marked with Instagram's AI label. If the connection drops while publishing,
Worldloop asks Instagram what happened, or asks you, and never posts the same Reel twice by itself.

Once six posts are at least two days old, it starts favouring the worlds, moods and camera moves
with more views, shares and saves, while still trying the rest.

## Files

```
app/worlds.py     ideas, hooks and captions (edit this to change the niche)
app/render.py     paid video service and spending rules
app/finish.py     crossfades, loop, text, sound
app/instagram.py  official Instagram API
app/autopilot.py  making and posting loops
app/learn.py      learns from results
data/             your Reels and queue (not committed)
tests/            python -m pytest
```
