# Clipper

Clipper watches your favourite Kick streamers while they're live. When chat suddenly
explodes (people spamming LMAO, 💀, "CLIP IT"), it grabs the 25 seconds before and
12 seconds after, turns it into a vertical 9:16 short with big captions and a title,
and posts it to YouTube Shorts, Instagram Reels and TikTok. It can ping you on
Discord every time.

It runs on your own computer. Leave it on while your streamers are live.

## 1. Start it

**Windows:** double-click `start-clipper.bat`. The first run installs ffmpeg and
everything else. Then it makes a settings file and stops.

**Mac/Linux:** `./start-clipper.sh`

## 2. Pick your streamers

Open `clipper_data\config.json` in Notepad and set the channels (the name from
`kick.com/<name>`):

```json
"channels": ["n3on", "stevewilldoit", "fousey"],
```

Check they're found: `start-clipper.bat check`
Check clipping works on your computer: `start-clipper.bat test` (makes a test clip
in `clipper_data\clips\selftest`).

Run it with no extra words and it starts watching. Until you switch a platform on,
clips are only saved to `clipper_data\clips\<streamer>\` so you can look at them first.

## 3. Switch on posting

### YouTube Shorts
1. Go to console.cloud.google.com and make a new project.
2. **APIs & Services → Library** → enable **YouTube Data API v3**.
3. **OAuth consent screen** → External → fill in the name and your email → add
   your own Google account under **Test users**.
4. **Credentials → Create credentials → OAuth client ID → Desktop app** → download
   the JSON file and save it as `clipper_data\youtube_client_secret.json`.
5. Run `start-clipper.bat auth youtube` and sign in with your channel's account.
6. In config.json set `"youtube": {"enabled": true, "privacy": "public"}`.

Know this:
- YouTube allows about **6 automatic uploads a day** on the free limit.
- Videos from a new, unreviewed Google project are **locked to private** until you
  ask Google for an audit (search "YouTube API audit and quota extension form").
- While the project is in "Testing", the sign-in expires every 7 days; run
  `auth youtube` again, or publish the consent screen.

### Instagram Reels
1. In the Instagram app: Settings → Account type → switch to **Creator** or **Business**.
2. Go to developers.facebook.com → **Create app** → add the **Instagram** product →
   **API setup with Instagram login**.
3. Add your Instagram account, then **Generate token**. Copy the token and your
   Instagram user ID.
4. In config.json:
   ```json
   "instagram": {"enabled": true, "user_id": "YOUR_ID", "access_token": "YOUR_TOKEN",
                 "graph_host": "graph.instagram.com", "api_version": "v21.0"}
   ```
Tokens last 60 days; generate a new one when posting stops working.

### TikTok
1. Go to developers.tiktok.com → **Manage apps → Connect an app**.
2. Add **Login Kit** and **Content Posting API**. Set a redirect URI (any web page
   you own works, e.g. your site or a GitHub Pages URL).
3. Put the **Client key** and **Client secret** in config.json under `tiktok`, with
   `"enabled": true`.
4. Run `start-clipper.bat auth tiktok`, open the link, approve, and paste back the
   address you land on.

With `"mode": "inbox"` (the default) clips land in your TikTok drafts and you tap
post. `"direct"` posts straight away, but TikTok keeps those private until it has
reviewed your app; apply for that in the developer portal.

### Discord ping (optional)
Discord channel → Edit → Integrations → Webhooks → New webhook → copy URL → paste
into `"discord_webhook"`.

## Tuning

Everything is in `clipper_data\config.json`:

- Too many clips? Raise `spike_multiplier` (3 → 4) or `cooldown_seconds`.
- Missing moments? Lower `spike_multiplier` or `clip_calls`.
- Clip starts too late or too early? Change `seconds_before` / `seconds_after`.
- `max_posts_per_day` stops spam that platforms punish.

## Tips for views

- Speed is everything: a clip posted 10 minutes after the moment beats one posted a day later.
- Focus on 1–2 streamers instead of 10.
- Only clip streamers who allow it. Many run clipping programs and pay per view.
- YouTube can refuse to pay out on unedited re-uploads ("reused content"). The
  captions and titles help; your own commentary or edits help more.

## Files

```
clipper/detector.py      spots moments from chat speed
clipper/kick.py          live status, stream address, live chat (follows whichever chat server Kick hands out)
clipper/recorder.py      keeps the last few minutes of the stream on disk
clipper/editor.py        vertical crop, captions, title
clipper/uploaders/       YouTube, Instagram, TikTok
clipper/pipeline.py      ties it all together
clipper_data/            your settings, sign-ins and clips (never uploaded to GitHub)
```
