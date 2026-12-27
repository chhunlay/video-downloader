# Architecture

Video Downloader is a small Flask server that runs on your own computer, a
Telegram bot, and a Windows desktop wrapper. All three share one download
module.

```
 phone / browser ──HTTP──► app.py (Flask) ──┐
                              │              │
 Telegram ──► telegram_bot.py ┼──────────────┼──► downloader.py ──► yt-dlp ──► the video site
                              │              │          │
 Windows ──► desktop_app.py ──┘              │          └──► ffmpeg (merge, trim, re-encode, subtitles)
   (pywebview window)                        │                 └──► trim_relay.py (local, YouTube trims)
                                             │
                        jobs.py (one folder + job.json per download, 24 h)
                        stats.py (download counts, no links or titles)
```

## Modules

| File | Job |
|---|---|
| `app/app.py` | Routes, form checks, background jobs, the access-code gate, security headers |
| `app/access.py` | The access code: who counts as "this Mac", the unlock cookie, wrong-code limit, phone links |
| `app/linkcheck.py` | Refuses links to private or local addresses and non-web links |
| `app/downloader.py` | Everything about fetching and converting: info, formats and sizes, download, trim, subtitles, TikTok without watermark, re-encode, cover art, batches |
| `app/facebook_photos.py` | Facebook albums: which links are allowed, finding the photos with gallery-dl, saving them, plain error messages |
| `app/faces.py` | Finding one person: the face models (downloaded once, checked by SHA-256), comparing faces, thumbnails |
| `app/trim_relay.py` | A relay on `127.0.0.1` that lets ffmpeg read YouTube in fast ranged chunks |
| `app/jobs.py` | Thread-safe job store: `<cache>/<id>/job.json` plus the files, cleaned after 24 h |
| `app/stats.py` | Appends one line per finished download (time, type, site, size) and sums them |
| `app/ytdlp_update.py` | Asks pypi.org for the newest yt-dlp, at most once a day, for the page's update notice |
| `app/telegram_bot.py` | The bot: quality buttons (only sizes Telegram can send, from `downloader.download_size()`), progress, upload, `ALLOWED_USERS` |
| `app/desktop_app.py` | Starts Flask on `127.0.0.1` and opens it in a native window |
| `app/templates/`, `app/static/` | The page (`index.html`, `downloads.js` with the list's rules, `script.js`, `style.css`, built `tailwind.css`) and the code page (`locked.html`, `locked.css`) |

## A download, step by step

1. The page posts the link to `/info` and shows the preview, sizes and
   subtitle languages.
2. Downloading posts the form to `/download`. `parse_download_form()` checks
   every field and the link; the server refuses new work under 2 GB free.
3. A job is created (`queued`) and runs on a thread; at most **2 run at once**
   (`JOB_SLOTS`).
4. `downloader.download_media()` downloads with yt-dlp, then ffmpeg merges,
   trims, burns subtitles or re-encodes. At equal resolution and frame rate it
   picks direct files over HLS (the trim relay needs them), then H.264 over AV1
   and VP9: a bigger download, but no re-encode. Progress goes into the job through
   hooks.
5. The page asks `/jobs/lookup` about all its unfinished jobs every second
   (every 3 seconds while the server can't be reached) and, when a job is
   `done`, saves the file from `/files/<id>/<name>`. One request covers every
   download; a stream each would hit the browser's limit of about 6
   connections.
6. The browser remembers its jobs, with the form fields for Retry and whether
   the file still has to be saved, for its *Downloads* list; the server
   deletes job folders after 24 hours.

Batches run each link in turn, skip and list failures, and zip the rest.

Photo albums (`run_photos()`) have their own single slot (`PHOTO_SLOTS`).
Facebook shows one photo per page, so finding them takes about a second each.
Every photo is saved as it's found and `options.last` remembers it. When
Facebook blocks or the connection drops, the job becomes `paused`;
`/jobs/<id>/continue` runs it again from there and `/jobs/<id>/finish` zips
what it has. `JobStore.reopen_album()` lets only one caller do either.

With face photos, the job first reads them (`preparing`), so a bad one fails
before the album starts. After the album, `find_person()` compares every face
(`checking`) and the job waits as `review` with its `matches`.
`/jobs/<id>/select` zips the picked photos.

## Where things are kept

| What | Where (macOS) |
|---|---|
| Working copies of downloads | `~/Library/Caches/Video Downloader/<job id>/` (temp folder elsewhere), 24 h |
| Download counts | `~/Library/Application Support/Video Downloader/download-stats.jsonl` (`%APPDATA%` on Windows) |
| Access code | `~/Library/Application Support/Video Downloader/access-code` (owner-only), unless `ACCESS_CODE` is set |
| Settings and secrets | `app/.env` (git-ignored); template in `app/.env.example` |
| Face models | `~/Library/Application Support/Video Downloader/models/`, 39 MB, after the first person search |
| Site login cookies | `app/cookies.txt` (git-ignored), Netscape format |

## Settings

| Variable (`app/.env`) | Used by | Default |
|---|---|---|
| `ACCESS_CODE` | Web app | A random code, saved as above |
| `TELEGRAM_BOT_TOKEN` | Bot | Required for the bot |
| `ALLOWED_USERS` | Bot | Empty: nobody may use the bot |
| `FAST_MODE_MAX_HEIGHT` | Bot | `480`, the bot's "Low" option |

## Security layers

In order, for a request from another device: access code → cross-site check
(for the Mac's own browser) → size limit → form and link checks
(`linkcheck.py`) → job limits. Every response gets the Content Security
Policy and security headers. Details and known limits: [SECURITY.md](../SECURITY.md).

## Tests

`cd app && python -m pytest` runs offline in a few seconds: yt-dlp, ffmpeg,
YouTube and DNS are faked.

| Tests | Cover |
|---|---|
| `test_downloader.py` | Formats, sizes, trim, subtitles, batches, cover art, re-encode decisions |
| `test_trim_relay.py` | The relay against a fake YouTube server on localhost |
| `test_jobs.py`, `test_stats.py` | Job store, cleanup, counting |
| `test_app.py` | Every route, jobs end to end, tunnel start and stop, security headers |
| `test_access.py` | Locking, unlocking, the cookie, limits, cross-site posts, phone links |
| `test_facebook_photos.py` | Album links, reading, saving, pausing, continuing, zipping, limits |
| `test_faces.py` | Face photos, models, the search, picking, privacy of the face data |
| `test_ytdlp_update.py` | Version comparison, bad answers, once a day, who sees the notice |
| `test_linkcheck.py` | Private, local and odd addresses, schemes |
| `downloads.test.js` | The download list's rules: order, buttons, texts, saving once (`node --test tests/downloads.test.js`) |
| `test_telegram_bot.py`, `test_desktop_app.py` | Bot helpers, `ALLOWED_USERS`, the desktop wrapper |

Shared fixtures (a temp job store, a fixed access code, no real DNS) are in
`tests/conftest.py`.
