# Changelog

All notable changes to this project are documented in this file, grouped by
release and ordered newest first. Releases have git tags from v0.21.0 on;
earlier versions are inferred from the commit history to give each meaningful
batch of work its own entry.

## [0.24.1] - 2026-12-27
### Changed
- A person search shows its two steps ("Step 1 of 2: getting the album to
  search it"), so it no longer looks like it's downloading every photo.

## [0.24.0] - 2026-12-27
### Added
- **Only one person:** add 1 to 5 photos of someone's face and the app finds
  the Facebook album photos they're in. You check *Found* and *Not sure*
  before downloading one zip.
### Security
- Faces are compared on this computer. The face photos and face data are
  deleted as soon as they're no longer needed and never sent to the page.

## [0.23.0] - 2026-12-27
### Added
- **Facebook photos:** paste a public album, post or page's Photos link and
  get every photo (up to 1,000) in one zip. Albums run beside video downloads
  and show how many photos are done.
- An album that Facebook blocks partway, or that loses the connection, pauses
  and keeps its photos: **Continue** goes on from the last one and **Save now**
  zips what's there. The row says when photos are missing.
- The counts under the page include photos.

## [0.22.0] - 2026-12-27
### Added
- The page warns when a newer yt-dlp is out, with a button that copies the
  update command. Only the computer running the app sees it. The app asks
  pypi.org for the newest version, at most once a day while it runs.

## [0.21.0] - 2026-12-26
### Changed
- The Telegram bot checks sizes before downloading and only offers qualities
  under Telegram's 50 MB limit. If HIGH is too big, it offers the best
  resolution that fits; if nothing fits, it says so at once instead of after
  the whole download.
- The bot's sizes are for the exact streams it will download, before any
  conversion. Files that grow past 50 MB when converted are still caught at the end.

## [0.20.0] - 2026-12-25
### Changed
- Videos download in H.264 when the site offers it at the same resolution and
  frame rate, instead of AV1. H.264 is already safe to post, so the "Optimizing
  for social media" step is almost skipped: 0.4 s instead of about a minute for
  a 10-minute 1080p60 YouTube video. The picture isn't compressed a second time.
- These downloads are bigger (313 MB instead of 167 MB for that video), so on a
  connection slower than about 2.5 MB/s they can take longer overall.
- 1440p, 4K and burned-in subtitles are still re-encoded.

## [0.19.2] - 2026-12-25
### Security
- The phone link is no longer on the page, because the access code in it was
  easy to leak in a screenshot. The terminal still shows it when the app starts.

## [0.19.1] - 2026-12-25
### Changed
- The page and the terminal show one phone link, by the Mac's name, and no
  longer show its IP address. The address is used only on computers without a
  `.local` name.

## [0.19.0] - 2026-12-25
### Added
- **Download list:** every download has its own row with its progress and a
  Cancel button, so several can be started without waiting. Running ones are
  always on top. It replaces the single progress card and "Recent downloads".
- **Retry** on failed or interrupted downloads, with the same link and options.
- **Save again** and **Delete** on finished downloads.
- Downloads survive a refresh, a sleeping phone or a dropped connection: the
  page shows "Reconnecting…", catches up by itself, and saves files that
  finished meanwhile (once, even with two tabs open).
- Tests for the list's rules (`app/tests/downloads.test.js`, needs Node.js),
  also run by GitHub Actions.

### Changed
- The page follows all downloads with one `/jobs/lookup` request a second.
  Successful ones are left out of the terminal's request log.
- To make Retry possible, this browser remembers the link and options of its
  last 50 downloads. The server's counts still never store links.

### Fixed
- Starting a second download hid the first one's progress and stopped it from
  saving by itself.
- Cancelling while the server can't be reached says so, instead of removing
  a download that was still running.
- A double click no longer starts the same download twice.

### Removed
- The `/progress/<job_id>` route: browsers allow about 6 open connections to
  a server, so one stream per download would freeze the page.

## [0.18.6] - 2026-12-24
### Added
- `SECURITY.md`: threats and what stops each one, your part, known limits,
  and private reporting.
- `CONTRIBUTING.md`: setup, branches, commits and the checklist for every change.
- `docs/architecture.md`, `docs/api.md` and four decision records in
  `docs/decisions/`.
- GitHub Actions runs the tests and `pip-audit` on every push to `main` and
  `staging`; Dependabot opens weekly update pull requests against `staging`.

### Changed
- README: Configuration, Security and Documentation sections, the current
  project layout, and tests and version badges.

## [0.18.5] - 2026-12-24
### Security
- Flask 3.1.2 → 3.1.3 and Pillow 12.2.0 → 13.0.0, fixing every known
  vulnerability `pip-audit` reports for them. One Pillow advisory has no fix
  yet (CVE-2026-137940); it is in `ImageMath`, which this app never uses.
  Cover art in MP3s was checked with a real download.
- `pip-audit` is in `requirements-dev.txt`: run `pip-audit -r requirements.txt`
  to check the packages.

## [0.18.4] - 2026-12-24
### Fixed
- The Windows build (`build_windows.bat`) now bundles the `static` folder.
  Without it the app's styles and script were missing from
  `VideoDownloader.exe`.

## [0.18.3] - 2026-12-24
### Security
- Every response carries a strict **Content Security Policy**: the page
  runs only its own script, with no inline scripts, `onclick=` handlers or
  inline styles, connects only to this server, and can't be framed by
  another site. Text from a video title could never run as code, even if
  it got into the page as HTML. Also `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, a referrer policy and a permissions policy.
- Tailwind is no longer loaded from its CDN, which ran someone else's
  script with full access to the page. The same version (3.4.17) now
  builds `app/static/tailwind.css`, served by the app. The page looks the same.

### Changed
- Buttons use `data-action` attributes and one click listener instead of
  inline `onclick` handlers.

## [0.18.2] - 2026-12-24
### Security
- Links to private or local addresses are refused: this Mac (`localhost`,
  `127.0.0.1`), the home network (`192.168.x.x`, `10.x.x.x`), link-local and
  cloud metadata addresses, including names that resolve to them and old
  number forms like `2130706433`. Only `http://` and `https://` links are
  accepted. Otherwise anyone allowed to send a link could make this Mac
  fetch pages on your own network, such as the router's (SSRF). The check
  runs in the downloader itself, so the web page, batches and the Telegram
  bot are all covered.

## [0.18.1] - 2026-12-24
### Security
- The Telegram bot is private: only the accounts in `ALLOWED_USERS`
  (in `app/.env`) can use it, for messages and quality buttons alike.
  Anyone else gets a short reply with their user ID and nothing is
  downloaded. **If you use the bot:** message it once, put the ID it
  replies with in `ALLOWED_USERS`, and restart it.

## [0.18.0] - 2026-12-24
### Security
- Other devices need an **access code**: a phone on your Wi-Fi or anyone
  with the public tunnel link sees a code page instead of the app, and every
  route answers 401 until the device is unlocked. The Mac itself needs no
  code. Tunnel visitors (who arrive through localhost) are never mistaken
  for the Mac.
- Unlock by opening the phone link shown on the Mac's page and in the
  terminal, or by typing the code. The device gets a 30-day cookie that
  holds a keyed hash, never the code (HttpOnly, SameSite=Strict). The code
  is compared in constant time, and 10 wrong codes lock a device out for
  15 minutes.
- Other websites can no longer make your browser start or delete
  downloads on this Mac (cross-site request check on POST and DELETE).
- Requests bigger than 1 MB are refused.

### Added
- The Mac's page shows phone links by name (`<mac>.local`, which keeps
  working on other networks) and by address. Unlocking keeps a shared
  `?url=` or `?text=` link and returns to it.
- `ACCESS_CODE` in `app/.env` sets your own code.

## [0.17.2] - 2026-12-19
### Changed
- yt-dlp updated from 2026.8.19 to 2026.12.12, to keep up with changes on
  YouTube and other sites.

### Fixed
- YouTube could leave out some formats because yt-dlp couldn't solve its
  JavaScript challenge. The solver package (`yt-dlp-ejs`) is now installed
  too: it uses Deno, which is already on this Mac.
 
## [0.17.1] - 2026-12-05
### Added
- README screenshots of the web app on a computer and a phone, in light
  and dark (GitHub shows the one matching your theme).

## [0.17.0] - 2026-11-24
### Added
- The download counts show the total size downloaded (e.g. "4.2 GB").

### Changed
- Telegram bot downloads now add to the same counts as the web page,
  once the video has reached the chat.

## [0.16.0] - 2026-11-22
### Added
- Download counts under the page: total, this week, video/audio split
  and the most used site ("No downloads yet" before the first one).
  Every browser and device adds to the same count. Only the time, type,
  site and size are saved, never the link or title.

## [0.15.0] - 2026-11-21
### Changed
- "Recent downloads" shows the newest 5 downloads, with a "Show N more"
  button for the rest (and "Show less" to fold them back).

## [0.14.2] - 2026-11-15
### Fixed
- Cancelling a download while it says "Optimizing" now stops ffmpeg too;
  before, the re-encode kept running in the background until it finished.
- A re-encode can no longer freeze on "Optimizing" forever when ffmpeg
  prints a lot of warnings (its log now goes to a file, not a pipe).
- Audio downloads can no longer hang on a slow cover-art image server
  (15-second timeout), and a broken image is skipped instead of saved.
- Audio downloads are a few seconds faster: the cover art uses the
  download's own details instead of looking the video up a second time.
- The desktop app now deletes finished files after 24 hours, like the
  web app; before, they stayed in the temp folder for good.

## [0.14.1] - 2026-10-25
### Removed
- The Save and Delete buttons in "Recent downloads". Finished files are
  still kept for 24 hours; expired entries keep their Remove button.

## [0.14.0] - 2026-10-17
### Added
- The preview names the site a link is from ("Vimeo · By ...").
- A "Supported sites" table in the README, from real tests of 12 sites.

### Changed
- Sites that need an account (Vimeo, Reddit) now say "This site needs
  you to be logged in" instead of "Video not found", and X posts
  without a video say so.

### Fixed
- A link to a video inside a playlist or mix (`watch?v=...&list=...`)
  downloads only that video, not the whole playlist.
- A link that is only a playlist or collection (e.g. an Internet
  Archive page with 10 videos) no longer downloads every video as if it
  were one; the preview points to batch mode instead.

## [0.13.0] - 2026-10-17
### Added
- Opening the page as `/?url=<link>` (or `?text=` with a link inside)
  fills in the link and loads its preview, then clears it from the
  address bar. The README shows how to set up a Share shortcut on
  iPhone and Android, and a bookmark for desktop browsers.

## [0.12.1] - 2026-10-17
### Changed
- The progress bar is solid indigo while downloading, then turns green
  when done or red when it fails, instead of an indigo-to-pink
  gradient. The percent takes the same color.

## [0.12.0] - 2026-10-17
### Added
- A detail line under the progress bar while downloading:
  "38 MB of 120 MB · 4.2 MB/s · 0:35 left". Parts that aren't known
  are left out, and the bar slides while the size is still unknown.

### Changed
- One bar for the whole download. Video and audio are filled by their
  sizes, so the bar no longer drops back to 0% when the audio starts;
  downloading fills 0-90%, merging and re-encoding the rest.
- Trimmed YouTube downloads are much faster (a 3:34 clip of a 6-hour
  video: about 1:48 before, a few seconds now). YouTube slows ffmpeg's
  single long request to playback speed, so ffmpeg now reads through a
  local relay that fetches in 10 MB chunks, like yt-dlp does. If the
  relay fails, the download is redone the old way.

### Fixed
- Trimmed downloads showed 0% the whole time; they now show progress.
- Subtitle files, fetched before the video, no longer move the bar.

## [0.11.1] - 2026-10-17
### Removed
- The Paste button in the link field. Links are pasted the usual way
  (long-press or Cmd/Ctrl+V); the Clear button stays.

## [0.11.0] - 2026-10-13
### Changed
- Phone layout: the thumbnail keeps the video's real shape (16:9, or a
  height-capped portrait for TikTok/Shorts) with a duration badge, and
  the header is smaller, so the download buttons show without scrolling.
- Video is the main button and Audio a secondary outlined one. A single
  TikTok link downloads without the watermark from the Video button (a
  note says so); the separate TikTok button now only appears in batch mode.
- Batch mode is opened with "Paste several links or a playlist" under the
  link field instead of a Single/Batch switch.
- Errors are shown in plain words ("This video is private", "This site
  isn't supported", ...) instead of raw yt-dlp messages.
- Labels use one style; the trim End field shows the video's length.

### Added
- Paste and Clear buttons in the link field.
- A summary on the Options row ("0:30–1:15 · Khmer .srt").
- A Cancel button while downloading.

### Fixed
- Accessibility: footer and hint text now meet WCAG AA contrast, every
  button is at least 44px tall, and the thumbnail has alt text.

## [0.10.4] - 2026-10-13
### Added
- The app version is shown in the page footer. It comes from
  `app/version.py`, and a test checks it matches the newest CHANGELOG
  entry.

## [0.10.3] - 2026-10-13
### Fixed
- YouTube downloads no longer fail straight away on "HTTP Error 403:
  Forbidden". The request is retried, and if YouTube keeps refusing, the
  download switches to YouTube's Android client (as it already did for
  "sign in to confirm" errors).

## [0.10.2] - 2026-10-13
### Changed
- The audio quality picker selects 320 kbps (the highest) by default
  instead of 192 kbps.

### Removed
- The "Save File" button under a finished download. The browser's own
  download popup does the job; History's Save button still re-downloads.

## [0.10.1] - 2026-10-13
### Fixed
- The browser's download popup is back. 0.10.0 moved downloads made on
  this computer into `~/Downloads` itself and skipped the browser
  download; now every download goes through the browser again, which
  saves it to `~/Downloads`.

### Changed
- The server's working copies moved out of the project, from
  `app/downloads/` to `~/Library/Caches/Video Downloader/` on macOS (the
  temp folder elsewhere); they are still deleted after 24 hours.

## [0.10.0] - 2026-10-13
### Added
- Downloads made on this computer are saved straight into `~/Downloads`
  and kept there; existing files are never overwritten (`Title (1).mp4`)
  and the browser no longer saves a second copy. Downloads from other
  devices still go through the browser and stay on the server for 24 h.
- English and Khmer auto-translated subtitles are offered for every video
  that has auto captions.

### Changed
- Subtitles are off unless switched on; the switch resets for each new
  video and reveals the language and .srt / Burn in choices.
- The public Cloudflare link only opens with `python app.py --tunnel`.
- The Video button uses the play icon; TikTok uses a phone icon.

### Fixed
- Subtitle languages showed codes like "en" instead of "English" when
  YouTube's first caption format had no name.

## [0.9.2] - 2026-10-13
### Changed
- Audio quality is picked after clicking Audio, the same way Video opens
  its resolution picker, instead of sitting in the Options panel. The
  Options toggle is hidden in batch mode, where it would now be empty.

## [0.9.1] - 2026-10-13
### Fixed
- The web app no longer leaves Cloudflare tunnels running. Flask's debug
  auto-reloader started a new `cloudflared` on every code change and never
  closed the old one; the app now runs one tunnel and closes it on exit,
  including on Ctrl+C and `kill`.
- Debug mode is off, so Flask's interactive debugger is no longer
  reachable through the public link.
- The app still starts (without a public link) when `cloudflared` isn't
  installed.

## [0.9.0] - 2026-10-12
### Added
- Audio quality choice for the web app: MP3 at 128, 192 or 320 kbps, or
  M4A (cover art is embedded in both).
- Trim: optional start/end time for video, audio and TikTok downloads;
  only the chosen part is downloaded.
- Subtitles: pick a language the video offers, then save an `.srt` next
  to the video or burn the subtitles into the picture. Burned subtitles
  use complex text shaping so Khmer renders correctly, and subtitles
  line up with trimmed clips.
- Batch / playlist mode: paste up to 50 links or a playlist link and get
  one `.zip`; failed links are skipped and listed.
- Recent downloads: each browser keeps its own history with Save and
  Delete; expired downloads are marked as such.
- Job system (`app/jobs.py`): every download gets its own folder and
  progress, survives a server restart, and is cleaned up after 24 hours.
- Safety limits for the public link: at most 2 downloads run at once
  (others wait as queued), new downloads are refused when the server has
  under 2 GB free, and deleting a running download stops it and frees
  its files.
- Tests for all of the above (148 tests).

### Changed
- Files stay available for 24 hours instead of being deleted after the
  first save.
- Two people downloading at the same time no longer see each other's
  progress or files.
- The remaining emojis on the page are replaced with outline icons.
- The download buttons and options now sit in their own section, so
  batch mode works without a preview.

## [0.8.6] - 2026-10-12
### Added
- Automated tests (pytest, 54 tests) for the download helpers, the web
  app routes and the Telegram bot's text helpers. They fake yt-dlp,
  ffmpeg and the network, so they run offline in under a second.
- `requirements-dev.txt` for the test tools, and a "Running the tests"
  section in the README.

## [0.8.5] - 2026-10-12
### Changed
- The logo above the title uses a simple outline download icon instead
  of an emoji.

## [0.8.4] - 2026-10-12
### Changed
- The theme toggle (sun/moon) and the low-quality warning use simple
  outline icons instead of emojis.

## [0.8.3] - 2026-10-12
### Changed
- Download buttons (Video, Audio, TikTok, Download) use simple outline
  icons instead of emojis.

## [0.8.2] - 2026-10-11
### Added
- README header with a centered title, tagline, badges (version,
  Python, Flask, yt-dlp, python-telegram-bot, FFmpeg, last commit) and
  quick links to each section.

## [0.8.1] - 2026-10-11
### Changed
- Cleaned up code comments: short and current, with long history notes
  removed. Every Python function now has a docstring with Parameters
  and Returns sections.
- Removed duplicate code, with no change in behavior:
  - One ffprobe helper replaces five near-identical calls; the bot's
    video-dimension probe moved into `downloader.py`.
  - Temp-file swap/cleanup, TikTok link detection, the watermark
    format id and size estimates (including the bot's TikTok size)
    now live in one place in `downloader.py`.
  - `download_media` is split into small helpers for format options,
    cover-art download and cover-art embedding.
  - The bot's two button handlers share one pending-link lookup, and
    progress/size labels share one formatter each.
  - `script.js` shares helpers for showing/hiding sections, the
    resolution picker and form POSTs.

### Fixed
- Embedding mp3 cover art no longer breaks on titles containing
  quotes (ffmpeg now runs without a shell), and a failed embed no
  longer leaves a stray `final_*.mp3` file behind.
- Picking "Video" on a link with no resolution list no longer reuses
  the previous video's resolution.

## [0.8.0] - 2026-09-14
### Changed
- Resolution picker redesigned as a tappable card grid instead of a
  dropdown `<select>`, each card showing its approximate file size
  (wires up the existing `get_resolutions_with_sizes` helper, which the
  `/info` endpoint wasn't using yet).
- Removed the standalone "Best available" card; the highest resolution
  is now pre-selected by default instead.

## [0.7.0] - 2026-09-07
### Added
- YouTube resolution picker and a custom Telegram bot icon.
- Approximate file size shown on each quality button before downloading.

### Changed
- Split `index.html`'s inline CSS/JS into separate static files for
  maintainability.

## [0.6.0] - 2026-09-06
### Added
- Per-link quality choice (Low/HQ) in the Telegram bot.
- Project README.

### Changed
- Smarter re-encode skip logic (avoids re-encoding when not needed).
- Reorganized project structure for clarity (`app/`, `legacy/`, `assets/`).
- Polished Telegram bot UX.

### Fixed
- Choppy/incompatible video playback after posting downloaded clips;
  animated Telegram progress updates.

## [0.5.0] - 2026-09-05
### Added
- Telegram bot for downloading videos via chat.
- YouTube fallback source and resolution picker.
- Real cover art on downloaded audio.

### Changed
- Refactored shared download logic.
- Forced mp4 output for consistent playback.

### Fixed
- Mobile "save video" download flow.
- Focused, clearer resolution-selection step.

## [0.4.0] - 2026-09-04
### Added
- TikTok downloads with watermark removed.
- Desktop app wrapper (`desktop_app.py`) and Windows `.exe` build support.

## [0.3.0] - 2026-04-07 to 2026-04-09
### Added
- Thumbnail artwork embedded in downloaded mp3 files.
- Square thumbnail cropping for mp3 artwork.

## [0.2.0] - 2025-12-14
### Added
- Flask web app front end for pasting links and downloading.

### Changed
- Improved backend download handling.

## [0.1.0] - 2024-11-01 to 2024-11-03
### Added
- Initial YouTube video/audio (mp3) download support.
- Initial TikTok video download support.

### Changed
- Downloads normalized to mp4/mp3 output.
- Library updates and code cleanup across the early download scripts.
