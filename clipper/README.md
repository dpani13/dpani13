# Autoclip

Watches live streams on Kick and Twitch, clips the moments when chat goes wild, turns them into
vertical videos with captions, and posts them to your YouTube, Instagram and TikTok.

It has to run on a computer that stays on while the streamers are live. No graphics card needed.

## Start it

1. Install [Python 3.12](https://www.python.org/downloads/).
2. Sign up at [upload-post.com](https://www.upload-post.com), create a profile, and connect your
   YouTube, Instagram and TikTok to it. Copy your API key.
   (Posting straight to TikTok needs an app TikTok has audited; this service has one.
   Check its current price and limits.)
3. Double-click `start.bat` (Windows) or run `./start.sh` (Mac/Linux) and paste the key when asked.

Without a key it still makes clips and saves them in `data/clips`.

## What it does by itself

- Checks every minute who is live and records the last few minutes.
- Makes a clip when many more *different people* than usual react within 10 seconds.
  Polls, bot commands and single spammers don't count.
- Posts the best waiting clip first: at most 10 a day, 20 minutes apart. Clips older than 6 hours are skipped.
- Skips gambling streams, and holds clips where a banned word is said or the speech couldn't be checked.
- Credits the streamer's channel on every video.

Change who it watches and all of these numbers in `config.toml`, then restart it.

## Commands

Run these inside this folder after activating `.venv`:

```
python -m autoclip.main list      what was clipped, posted, held or refused
python -m autoclip.main post 12   post held clip 12 after you've watched it
python -m autoclip.main drop 12   throw clip 12 away
python -m autoclip.main setup     change the posting key
```

## Good to know

- Neon openly pays clippers. For anyone else, check they're fine with reposted clips: a copyright
  claim counts against your account.
- Kick has no official viewer chat feed, so this uses the one its website uses. If Kick changes it,
  `autoclip/sources.py` needs an update.
- Tests: `python -m pytest`
