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

**Easiest:** double-click `install.bat`. It installs Python if needed, puts the
clipper in `%LOCALAPPDATA%\KickClipper`, starts it, and starts it again each time
you log in. Clips go to the `clips` folder there. To undo the auto-start, press
Win+R, type `shell:startup` and delete **Kick Clipper**.

Or by hand:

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

## YouTube posting

Each new clip's vertical version can go straight to your channel as a Short,
with a title picked from what chat was spamming (😂, 😳 or 🔥 style) and a
credit link to the streamer's Kick channel. This uses YouTube's official
upload system, which is free.

### One-time setup (about 10 minutes)

1. Go to [console.cloud.google.com](https://console.cloud.google.com/), sign in with
   the Google account that owns your YouTube channel, and **create a project**
   (any name, e.g. "Kick Clipper").
2. Open **APIs & Services → Library**, search **YouTube Data API v3**, click **Enable**.
3. Open **Google Auth Platform** (called "OAuth consent screen" on some accounts):
   - Click **Get started**, fill in an app name and your email, and pick **External**.
   - Under **Audience**, check that the Google account that owns your YouTube channel
     is listed as a **test user** (add it with **+ Add users** if not).
   - Leave the app in **Testing**. ("Publish app" needs a website and privacy policy
     page, which you don't need.) In Testing, Google signs the clipper out about
     every 7 days: the window then says **POSTING PAUSED**. Run `start.bat youtube`
     again and waiting clips post on their own within 30 minutes. You don't need to restart.
4. Go to **Clients → Create client**, choose **Desktop app**, create it and
   **download the JSON** file.
5. Rename that file to `client_secret.json` and put it in this `clipper` folder.
6. Run `start.bat youtube` from a Command Prompt in this folder. A browser opens.
   Pick your channel and allow it. You'll see "Google hasn't verified this app".
   That's expected because it's your own app: click **Advanced → Go to ... (unsafe)**.

After that, `start.bat` posts new clips automatically.

### Going public

YouTube keeps every video uploaded by a new, unverified app **private**, even
when the clipper asks for public. The clipper notices this and says so in the window.
To lift it, request YouTube's free review with the
[YouTube API audit form](https://support.google.com/youtube/contact/yt_api_form).
Until it's approved, either switch videos to public in YouTube Studio, or use
review mode (below).

### Choosing what gets posted

These modes work the same for `youtube_mode`, `instagram_mode` and `tiktok_mode`:

| Mode | What happens |
|---|---|
| `"auto"` (default) | every new clip is uploaded right away |
| `"review"` | clips wait. Run `start.bat review` to watch each one and press `y` to post, `e` to post with your own title, `n` to skip |
| `"off"` | never post |

Other settings: `youtube_privacy` (`"public"`, `"unlisted"`, `"private"`),
`youtube_max_per_day` (default 10, which keeps you inside YouTube's free daily
allowance), `youtube_title` (your own title, e.g. `"{Ch} WENT CRAZY 😂"`),
`youtube_description` (`{channel}`, `{link}` and `{tags}` are filled in).

If YouTube's daily allowance runs out, clips wait and post automatically later.
Each clip's `info.json` records its YouTube link, or why it wasn't posted.

## Instagram posting

Each new clip goes to Instagram as a Reel, with the same chat-based title, a
credit line and hashtags. This uses Meta's official Instagram API, which is free.

### What you need

- An Instagram **Professional** account (Business or Creator). Switch in the Instagram
  app under Settings → Account type and tools. It's free.
- A **Facebook Page** linked to that Instagram account. Create one if needed, then
  in the Instagram app go to Edit profile → Page and connect it.

### One-time setup (about 10 minutes)

1. Go to [developers.facebook.com](https://developers.facebook.com/), log in with the
   Facebook account that manages the Page, and click **My Apps → Create App**.
   Pick the use case for managing everything on your Page / Instagram (or **Other → Business**).
2. In the app, add the **Instagram** product. If asked, choose the
   **API setup with Facebook login** (the Facebook Page option).
3. Open **App settings → Basic** and note the **App ID** and **App Secret**.
4. Open the [Graph API Explorer](https://developers.facebook.com/tools/explorer/), select
   your app, and add these permissions: `instagram_basic`, `instagram_content_publish`,
   `pages_show_list`, `pages_read_engagement`, `business_management`.
   Click **Generate Access Token**, tick your Page and Instagram account, and copy the token.
5. Run `start.bat instagram` from a Command Prompt in this folder and paste the App ID,
   App Secret and token when asked.

The clipper turns that short-lived token into one that doesn't expire and saves it
in `data/instagram.json`. Keep that file private: it can post to your account.

Because the app is yours and you're its admin, it can post to your own account
without Meta's app review.

### Limits

Instagram allows up to 50 posts per account per 24 hours through its API.
The clipper stops at `instagram_max_per_day` (default 20). Other settings:
`instagram_caption` (`{title}`, `{channel}`, `{link}` and `{tags}` are filled in),
`instagram_share_to_feed` (also show the Reel on your profile grid),
`instagram_api_version` (Meta's API version, `v24.0`; only change it if Instagram
says the version is too old, then run `start.bat instagram` again).

## TikTok posting

Each new clip goes to TikTok with the same chat-based title and hashtags. This
uses TikTok's official Content Posting API, which is free.

### Draft or direct

TikTok is stricter than the other two. Until TikTok approves your app in its
review, it won't let the app post publicly. Pick how clips arrive with
`tiktok_post_as`:

| `tiktok_post_as` | What happens |
|---|---|
| `"draft"` (default) | the clip lands in your TikTok inbox. Open TikTok, add a trending sound if you like, tap **Post**. Works on a public account right away |
| `"direct"` | posted straight to your profile, no taps needed. Before TikTok's approval, this only works if your account is **private**, and posts come out "only me" |

Once TikTok approves your app, switch to `"direct"` for fully automatic posting.

### One-time setup (about 15 minutes)

1. Go to [developers.tiktok.com](https://developers.tiktok.com/), log in, and
   **create an app** (Manage apps → Connect an app). Choose **Desktop** as the platform.
2. Add the products **Login Kit** and **Content Posting API**.
   - Under Login Kit, add this **Redirect URI**: `http://localhost:8723/callback/`
   - Under Content Posting API, turn on **Direct Post** if you want direct mode.
   - Make sure the scopes `user.info.basic`, `video.upload` and `video.publish` are added.
3. To try it straight away, use the app's **Sandbox** and add your own TikTok
   account as a **target user**. To post for real, submit the app for review
   (describe it as "posts my own stream clips to my own TikTok account").
4. Copy the app's **Client key** and **Client secret**.
5. Run `start.bat tiktok` from a Command Prompt in this folder, paste the key and secret,
   then log in to TikTok in the browser that opens and tap **Authorize**.

The sign-in is saved in `data/tiktok.json` and renews itself. Keep that file
private. If it ever stops working, run `start.bat tiktok` again.

### Getting approved for public posting

In the developer portal, submit your app for review, and for public Direct Post
apply for TikTok's Content Posting audit. Until then use draft mode.

Other settings: `tiktok_privacy` (for direct mode: `"PUBLIC_TO_EVERYONE"`,
`"MUTUAL_FOLLOW_FRIENDS"`, `"FOLLOWER_OF_CREATOR"` or `"SELF_ONLY"`. If your
account can't use the one you picked, the clipper uses "only me" and says so),
`tiktok_max_per_day` (default 10), `tiktok_caption` (`{title}`, `{channel}`, `{link}`, `{tags}`).

## Settings (`config.json`)

| Setting | Default | What it does |
|---|---|---|
| `channels` | `["n3on", "togi", "tjr", "stevewilldoit"]` | Kick channel names (from the URL, e.g. `kick.com/n3on`) |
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

## Files

```
run.py                 starts the clipper
kickclip/main.py       watches channels and runs everything
kickclip/kick.py       Kick channel info and live chat
kickclip/recorder.py   keeps the last few minutes of the stream on disk
kickclip/detector.py   decides when a moment is clip-worthy
kickclip/editor.py     cuts, makes the vertical version, adds captions
kickclip/posting.py    daily limits and retries shared by all platforms
kickclip/youtube.py    YouTube sign-in, titles and uploads
kickclip/instagram.py  Instagram sign-in and Reels uploads
kickclip/tiktok.py     TikTok sign-in and uploads (draft or direct)
kickclip/review.py     the review-before-posting screen
kickclip/selftest.py   the fake-stream test
```
