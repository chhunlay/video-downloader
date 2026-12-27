<div align="center">

# Video Downloader

**Download YouTube and TikTok videos, watermark-free and ready to re-post, from the web or Telegram.**

[![Version](https://img.shields.io/badge/version-0.24.0-blue)](CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![yt-dlp](https://img.shields.io/badge/yt--dlp-2026.12.12-FF0000?logo=youtube&logoColor=white)](https://github.com/yt-dlp/yt-dlp)
[![python-telegram-bot](https://img.shields.io/badge/python--telegram--bot-21.10-26A5E4?logo=telegram&logoColor=white)](https://python-telegram-bot.org/)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-required-007808?logo=ffmpeg&logoColor=white)](https://ffmpeg.org/)
[![Tests](https://img.shields.io/github/actions/workflow/status/chhunlay/video-downloader/tests.yml?branch=main&label=tests)](https://github.com/chhunlay/video-downloader/actions/workflows/tests.yml)
[![Last commit](https://img.shields.io/github/last-commit/chhunlay/video-downloader)](https://github.com/chhunlay/video-downloader/commits)

[Features](#features) · [Setup](#setup) · [Web app](#running-the-web-app) · [Telegram bot](#running-the-telegram-bot) · [Sites](#supported-sites) · [Security](#security) · [Tests](#running-the-tests) · [Docs](#documentation) · [Changelog](CHANGELOG.md)

</div>

Downloads videos from YouTube and TikTok (TikTok comes back with the
watermark removed) via a web app or a Telegram bot, both backed by the
same `downloader.py`. Downloaded video/TikTok clips are automatically
re-encoded to be safe to re-post on Instagram, TikTok, and Facebook -
fixing the choppy playback and slow uploads you get from posting a raw
downloaded file directly.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/desktop-dark.png">
    <img src="docs/screenshots/desktop-light.png" alt="Video Downloader with a YouTube video loaded and the resolution picker open" width="640">
  </picture>
  &nbsp;
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/phone-dark.png">
    <img src="docs/screenshots/phone-light.png" alt="Video Downloader on a phone" width="200">
  </picture>
</p>
<p align="center"><sub>Shown with Big Buck Bunny (Blender Foundation, CC BY). The screenshots follow your GitHub light or dark theme.</sub></p>

## Features

Web app:

- **Video, audio or TikTok without watermark**, with a resolution picker
  showing each option's size.
- **Ready to post, faster** - when a site offers H.264 at the quality you
  picked (YouTube does up to 1080p), that version is downloaded, so the slow
  re-encode is skipped. 1440p and 4K still need it.
- **Audio quality** - picked after clicking Audio: MP3 at 128, 192 or
  320 kbps (320 is selected by default), or M4A, with cover art.
- **Trim** - type a start and/or end time (`90`, `1:30`, `1:02:03`) and
  only that part is downloaded. YouTube trims run at full speed: a small
  local relay (`trim_relay.py`) fetches the part ffmpeg needs in chunks,
  because YouTube slows ffmpeg's own single request to playback speed.
- **Subtitles** - off unless you switch them on. Pick a language the video
  offers (plus English and Khmer auto-translations), then save it as an
  `.srt` next to the video or burn it into the picture (Khmer included).
- **Batch / playlist** - paste up to 50 links, or a playlist link, and
  get them back as one `.zip`. Links that fail are skipped and listed.
- **Facebook photos** - paste a public album, post or page's Photos link and
  get every photo in one `.zip`. If Facebook stops partway, **Continue** goes
  on from the last photo. See [Facebook photos](#facebook-photos).
- **Only one person** - add a few photos of someone's face and get only the
  album photos they're in, after checking the result yourself.
- **Download list** - start several downloads without waiting: each has its
  own row with a progress bar, size, speed and time left
  (`38 MB of 120 MB · 4.2 MB/s · 0:35 left`) and a **Cancel** button. Two run
  at once and the rest wait. Failed ones have **Retry**.
- **Nothing gets lost** - refresh the page, let the phone sleep or lose the
  Wi-Fi: the list catches up and saves what finished meanwhile.
- **Many sites** - YouTube and TikTok, plus Facebook, Instagram, X,
  SoundCloud, Dailymotion, the Internet Archive and more (see
  [Supported sites](#supported-sites)). The preview names the site.
- **Send from your phone** - open the page as `/?url=<link>` and the
  preview loads by itself, so a Share shortcut on iPhone or Android (or a
  browser bookmark) can send a video straight to it.
- **Past downloads** - stay in the same list, remembered by each browser
  (with their links, for Retry), so you can save a file again or delete it.
  The newest 5 finished ones are shown, with a **Show N more** button for the
  rest. The server keeps its copy for 24 hours.
- **Download counts** - under the page: `128 downloads · 4.2 GB ·
  14 this week · 70% video, 30% audio · YouTube most used` ("No downloads
  yet" before the first one). Telegram bot downloads count too.
- **Update warning** - when a newer yt-dlp is out, the page says so on the
  computer running the app, with a button that copies the update command. Old
  versions stop working when sites change. See [Updating yt-dlp](#updating-yt-dlp).

## Requirements

- Python 3.11+
- [ffmpeg](https://ffmpeg.org/download.html) on your system PATH
  (required for the re-encode step and for audio downloads; video
  downloads without it will just skip that step)

## Setup

```
cd app
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Configuration

Copy `app/.env.example` to `app/.env` and fill in what you use. The file is
git-ignored: it holds secrets.

| Setting | For | If left out |
|---|---|---|
| `ACCESS_CODE` | The code other devices enter (see [Access code](#access-code-for-other-devices)) | A random code is made and kept for you |
| `TELEGRAM_BOT_TOKEN` | The Telegram bot, from @BotFather | The bot won't start |
| `ALLOWED_USERS` | Telegram user IDs allowed to use the bot, comma-separated | Nobody can use the bot |
| `FAST_MODE_MAX_HEIGHT` | Height of the bot's "Low" option | `480` |

## Running the web app

```
python app.py
```

Open **http://localhost:5050**. Paste a link, pick
Video or Audio and the quality, and download. Open **Options** for trim
and subtitles, or tap **Paste several links or a playlist** for a batch.
TikTok links download without the watermark from the Video button.
Finished files are saved by your browser (to `~/Downloads` by default).
The server's working copies live outside the project, in
`~/Library/Caches/Video Downloader/` on macOS (the temp folder elsewhere),
and are deleted after 24 hours.
The download counts are kept for good in
`~/Library/Application Support/Video Downloader/download-stats.jsonl` on
macOS (`%APPDATA%` on Windows), shared by the web app and the Telegram bot.
Each line holds only the time, type, site and size of one finished
download, never the link or title. Delete the file
to start counting from zero.

To also get a public link, install
[cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
(`brew install cloudflared`) and start with:

```
python app.py --tunnel
```

It prints one `*.trycloudflare.com` address and closes it when the app
stops. The server doesn't auto-reload: restart it after changing the code.

### Facebook photos

Tap **Download Facebook photos**, paste the link and click **Download all
photos**. An album link pasted in the normal box switches there by itself.

| Link | Gets |
|---|---|
| Album: `facebook.com/media/set/?set=...` | The whole album |
| Post: `facebook.com/<name>/posts/...` or a `share/p/` link | That post's photos |
| Photo: `facebook.com/photo/?fbid=...&set=...` | The whole album it's in; without `set=`, that one photo |
| Page: `facebook.com/<name>/photos` | The page's recent photos, often not all of them: use its album links instead |

- **Public photos only.** The app doesn't log in to Facebook.
- **About one photo a second**, up to 1,000 per download. Albums run one at a
  time and never hold up videos. The computer has to stay awake.
- **Paused?** Facebook sometimes stops showing photos for a while. The ones
  you have are kept for 24 hours: **Continue** goes on from there, **Save now**
  zips them as they are.
- If there are fewer photos than Facebook lists, the row says so. Videos in an
  album are skipped.
- Only download photos you're allowed to use.

#### Only one person

1. Choose **Only one person** and add 2 to 5 clear, front-facing photos, each
   with only that person in it (JPG or PNG; HEIC works in Safari).
2. Click **Find this person**. The whole album is still downloaded first,
   because every photo has to be looked at.
3. When the row says **Ready to check**, click **Check photos**. *Found* is
   ticked, *Not sure* isn't. Fix any mistakes and download the zip.

Side views, sunglasses, masks, blur and very small faces can be missed, and
people who look alike (family) can be mixed up. Use it only for yourself or
people who are fine with it.

The search runs on the computer running the app; no photo is sent anywhere.
The face photos are deleted once read, the face data once the search ends.
The first search downloads the face models (39 MB) from OpenCV's model
collection to `~/Library/Application Support/Video Downloader/models`.

It relies on [gallery-dl](https://github.com/mikf/gallery-dl), which may need
an update (`pip install -U gallery-dl`) when Facebook changes its pages.

### Updating yt-dlp

When the page says yt-dlp is out of date, click **Copy update command**, paste
it in Terminal, press Return, then restart the app (and the Telegram bot, if
it's running). The command updates the copy inside `app/.venv`.

To know this, the app asks pypi.org for yt-dlp's newest version when the page
opens, at most once a day while it runs (an hour after a failed try). The
request says nothing about you or your videos. The Windows `.exe` doesn't
check: it has to be rebuilt to update.

### Access code for other devices

The Mac running the app can always use it. **Every other device** (a phone
on your Wi-Fi, or anyone opening the public link) has to enter an access
code first, so nobody else on the network or the internet can download
through your Mac, see your downloads or delete them.

- The code is made the first time the app starts and kept in
  `~/Library/Application Support/Video Downloader/access-code`. To choose
  your own, set `ACCESS_CODE=` in `app/.env`.
- **Easiest:** when the app starts, the terminal shows a phone link with the
  code in it. Open it once on the phone; it stays unlocked for 30 days. For the public link, add `?code=<the code>` to its
  address the first time.
- Or type the code on the page that asks for it. After 10 wrong codes a
  device has to wait 15 minutes.
- Delete the `access-code` file and restart to make a new code and lock
  every device out again.

### Sending links from your phone or browser

Open the page with a link in its address and the preview loads by itself:
`http://<your-mac>.local:5050/?url=<link>`. `?text=` works too and picks
the first link out of shared text like "Song title https://...". Find
`<your-mac>` with `scutil --get LocalHostName`; the phone must be on the
same Wi-Fi, and unlocked once with the phone link (see above) for that same
address. A locked phone asks for the code and then carries on with the link.

**iPhone (Shortcuts app):** New shortcut, then:

1. Tap the **(i)** button and turn on **Show in Share Sheet**; set it to
   receive **URLs** and **Text**.
2. Add **URL Encode** (input: *Shortcut Input*).
3. Add **Text**: `http://<your-mac>.local:5050/?text=` followed by the
   *URL Encoded Text* variable.
4. Add **Open URLs** (input: that *Text*).

Name it "Download video". In YouTube or TikTok, tap **Share → More →
Download video**.

**Android:** install **HTTP Shortcuts**, make a shortcut of type
**Browser Shortcut** with the address above ending in `?text={share}`
(turn on *Share text* under the trigger options), and pick it from
**Share** in YouTube or TikTok.

**Mac browser:** add a bookmark with this address, then click it on a
video page:

```
javascript:location='http://localhost:5050/?url='+encodeURIComponent(location.href)
```

## Running the Telegram bot

1. Message [@BotFather](https://t.me/BotFather) on Telegram, send
   `/newbot`, and follow the prompts to get a bot token.
2. Copy the token into a `.env` file:

   ```
   cd app
   cp .env.example .env
   # then edit .env and paste your token in place of the placeholder
   ```
3. Run it:

   ```
   python telegram_bot.py
   ```
4. Message your bot a YouTube or TikTok link. It'll show quality buttons
   (one per resolution for YouTube, Low/HIGH for other sites), then send the
   video back once it's ready.

**50 MB limit.** Telegram bots can't send bigger files, so the bot checks the
sizes first and only offers the qualities that fit. If none do, it says so
before downloading anything. Some sites don't report sizes, and some videos
grow when they're converted (TikTok, 1440p and 4K), so the finished file is
checked again before it's sent.

**The bot is private.** Only the Telegram accounts in `ALLOWED_USERS` can
use it, because anyone can find a bot by its name and every download uses
your Mac. The first time, message the bot: it replies with your user ID.
Put it in `app/.env` (several IDs separated by commas) and restart the bot:

```
ALLOWED_USERS=123456789
```

## Supported sites

Any site [yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)
supports can be tried: paste the link, and if a preview appears it works.
The preview names the site ("Vimeo · By ..."). Tested on 17 Oct 2026:

| Site | Works? | Notes |
|---|---|---|
| YouTube | Yes | Fast trims, subtitles, resolution picker |
| TikTok | Yes | No watermark |
| Facebook, Instagram | Yes | Public videos and reels; private posts need cookies |
| X (Twitter) | Yes | Posts with a video |
| Dailymotion, Twitch clips | Yes | |
| SoundCloud, Bandcamp | Yes | Use **Audio** |
| Internet Archive | Yes | Free public-domain films; a page with several videos is a playlist, so use batch mode |
| Vimeo, Reddit | With cookies | Both now need a logged-in account |
| Bilibili | Unreliable | Preview works; downloads from outside China are often cut off |
| Netflix, Disney+, Prime Video, ... | No | Copy-protected (DRM) |

A link to a whole playlist or collection asks you to use **Paste several
links or a playlist**; a link to one video inside a playlist downloads
just that video.

### Cookies for login-only sites

Vimeo, Reddit and private Instagram/Facebook posts only work with real
session cookies:

1. Export cookies from a browser where you're logged in to that site,
   using an extension like *Get cookies.txt LOCALLY* (Netscape format).
2. Save the exported file as `app/cookies.txt` and restart the app.

The file is in `.gitignore`, so it never reaches GitHub. Use a spare
account if you can: the cookies give full access to it.

## Security

The app is built to be safe to leave running at home:

| | |
|---|---|
| **Other devices need a code** | Your phone unlocks once with a link; strangers on your Wi-Fi or the tunnel link get nothing |
| **The bot is private** | Only your Telegram account can use it |
| **No reaching your network** | Links to your router, this Mac or other private addresses are refused |
| **No outside scripts** | A strict Content Security Policy; nothing loads from other servers |
| **Checked packages** | Pinned versions, checked with `pip-audit` on every push |

What each protection covers, what you need to do, the known limits, and how
to report a problem privately: [SECURITY.md](SECURITY.md).

## Running the tests

```
cd app
pip install -r requirements-dev.txt
python -m pytest
node --test tests/downloads.test.js    # the download list's rules (needs Node.js)
```

The tests cover the download helpers (formats, trim, subtitles, batch
links), the trim relay, the job store and its progress, the web app
routes, the access code, the link check, security headers and the bot.
yt-dlp, ffmpeg, YouTube and DNS are faked (the relay tests use a fake
server on localhost), so the whole suite runs offline in a few seconds.
GitHub Actions runs it, plus `pip-audit`, on every push.

Check the packages for known vulnerabilities with
`pip-audit -r requirements.txt`.


### Changing the page's styles

The page uses [Tailwind CSS](https://tailwindcss.com/) classes, built into
`app/static/tailwind.css` (only the classes the page uses). After adding or
changing classes in `templates/` or `static/script.js`, rebuild it (needs
[Node.js](https://nodejs.org/)):

```
cd app
npx tailwindcss@3.4.17 -c tailwind.config.js -i tailwind.input.css -o static/tailwind.css --minify
```

Own styles go in `static/style.css`. The page's security policy refuses
inline scripts, `onclick=` attributes and `style=` attributes: use
`data-action` for buttons (see the end of `static/script.js`) and classes
for styles.

## Building a standalone Windows app

See [`app/BUILD_WINDOWS.md`](app/BUILD_WINDOWS.md) for turning the web
app into a single double-clickable `.exe` (`desktop_app.py` +
PyInstaller) - no Python install needed on the machine that runs it.

## Documentation

| Document | For |
|---|---|
| [docs/architecture.md](docs/architecture.md) | How it's built: modules, a download step by step, where things are kept, settings, tests |
| [docs/api.md](docs/api.md) | Every HTTP route, its fields and replies, and the job format |
| [docs/decisions/](docs/decisions/) | Why the big choices were made |
| [SECURITY.md](SECURITY.md) | Threats, protections, your part, known limits, reporting |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Branches, commits and the checklist every change needs |

## Project layout

```
app/
  app.py                 Flask web app: routes, jobs, access gate, security headers
  access.py              Access code for other devices
  linkcheck.py           Refuses links to private or local addresses
  facebook_photos.py     Finds and saves the photos of a Facebook album or post
  faces.py               Finds one person in photos (OpenCV, on this computer)
  jobs.py                Per-download jobs: one folder + job.json each, 24 h cleanup
  stats.py               Download counts under the page (web app + Telegram bot)
  ytdlp_update.py        Checks pypi.org for a newer yt-dlp
  version.py             App version shown in the page footer (matches CHANGELOG.md)
  telegram_bot.py        Telegram bot
  downloader.py          Shared yt-dlp/ffmpeg download + re-encode logic
  trim_relay.py          Local relay so trimmed YouTube downloads run at full speed
  desktop_app.py         pywebview wrapper for the Windows build
  templates/             Web app page (index.html) and access code page (locked.html)
  static/                Web app script and styles, including the built tailwind.css
  tailwind.config.js     Builds static/tailwind.css (see Changing the page's styles)
  tests/                 pytest suite (run from app/)
docs/                    Architecture, API, decision records, screenshots
legacy/
  tiktok_downloader.py, youtube_downloader.py, youtube_downloader_v2.py
  Early standalone scripts, superseded by app/ - kept for reference.
```
