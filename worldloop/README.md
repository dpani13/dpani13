# Worldloop

Makes original "surreal AI worlds" Reels on your own graphics card and posts them
to your Instagram on a schedule. It is separate from Driftcam and shares no code with it.

Each Reel is about 10 seconds, 1080×1920: three AI-rendered shots of one impossible place,
a text hook, an original ambient soundtrack, and an ending that loops into the start.

It can't promise followers or income. It makes consistent, original posting cheap.

## What you need

- A PC with an NVIDIA card (12 GB of video memory recommended), switched on when Reels render and post
- [Python 3.12](https://www.python.org/downloads/release/python-3120/)
- About 15 GB of free disk space

## Start it

- **Windows:** double-click `start.bat`
- **Linux:** `./start.sh`

Then open http://localhost:8001. The first start downloads several GB.

To look around without a graphics card, run `start.bat demo` or `./start.sh demo`.
Demo mode draws placeholder pictures, never posts, and keeps its own separate queue.

Press **Make a Reel** and judge a few results before connecting Instagram.

## Connect Instagram (once)

1. Create the Instagram account and switch it to a **Professional** account (Creator or Business).
2. At [developers.facebook.com](https://developers.facebook.com), create an app and add the
   **Instagram** product with **Instagram login**.
3. Add your Instagram account to the app and accept any invitation it sends. Allow
   `instagram_business_basic`, `instagram_business_content_publish` and
   `instagram_business_manage_insights`.
4. Generate an access token for the account in the app dashboard.
5. Copy `.env.example` to `.env` and paste the token after `INSTAGRAM_TOKEN=`.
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
app/render.py     video model
app/finish.py     crossfades, loop, text, sound
app/instagram.py  official Instagram API
app/autopilot.py  making and posting loops
app/learn.py      learns from results
data/             your Reels and queue (not committed)
tests/            python -m pytest
```
