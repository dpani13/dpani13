# Worldloop

Makes original "surreal AI worlds" Reels and posts them to your Instagram on a schedule.

Each Reel is about 10 seconds, 1080×1920: three AI-rendered shots of one impossible place,
a text hook, an original ambient soundtrack, and an ending that loops into the start.

It can't promise followers or income. It makes consistent, original posting cheap.

## What you need

- A PC with an NVIDIA card. 8 GB of video memory is the minimum, 12 GB is better
- 16 GB of system memory at the least; 32 GB is better
- [Python 3.12](https://www.python.org/downloads/release/python-3120/)
- About 15 GB of free disk space

Rendering is free apart from electricity.

## Start it

- **Windows:** double-click `start.bat`
- **Linux:** `./start.sh`

Then open http://localhost:8001. The first start downloads several GB, and so does the first Reel,
unless the same video model is already on the PC.

`start.bat demo` or `./start.sh demo` shows the app without a graphics card, using placeholder
pictures that never post.

**If it's slow:** close games and other apps, and try **Picture size: Small**. The black window prints
how long each step took, for example `Shot 1 at 448x768: prompt 9s, video 25s, decode 8s`.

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
5. Copy `.env.example` to `.env`, if you haven't already, and paste the token after `INSTAGRAM_TOKEN=`.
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

## Paid cloud rendering (optional)

`start.bat cloud` or `./start.sh cloud` uses Google's Veo 3.1 Lite through [fal.ai](https://fal.ai)
instead of your graphics card. It is never used otherwise. Copy `.env.example` to `.env` and paste your
key after `FAL_KEY=`. In December 2026 a Reel cost about $0.36 at 720p or $0.60 at 1080p
([current prices](https://fal.ai/models/fal-ai/veo3.1/lite)), and rejected Reels cost the same as posted
ones. There is no spending limit unless you set one in the app, so keep automatic top-up off at fal.ai.

## Files

```
app/worlds.py     ideas, hooks and captions (edit this to change the niche)
app/local.py      free rendering on your graphics card
app/render.py     paid video service and spending rules
app/finish.py     crossfades, loop, text, sound
app/instagram.py  official Instagram API
app/autopilot.py  making and posting loops
app/learn.py      learns from results
data/             your Reels and queue (not committed)
tests/            python -m pytest
```
