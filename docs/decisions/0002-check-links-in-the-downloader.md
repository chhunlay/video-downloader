# 0002: Check links for private addresses inside the downloader

**Status:** Accepted · 2026-12-24

## Context
The app fetches any link it's given, from the owner's computer. A link to
`192.168.0.1`, `localhost:5050` or `169.254.169.254` would let whoever sends
it reach things only that computer can reach (server-side request forgery).
Links arrive from the page, batch lists, playlists and the Telegram bot.

## Decision
`linkcheck.check_public_link()` allows only `http` and `https` links whose
host is, and resolves only to, public addresses. It is called at the top of
`downloader.get_video_info()` and `downloader.download_media()`, so every
caller is covered; the form and the bot also call it early to answer at once.

## Consequences
- One place to keep correct, and no path around it.
- Names that don't resolve pass through: they can't reach anything, and
  yt-dlp then reports "couldn't reach the site" as usual.
- A public site could still redirect to a private address after the check,
  or change its DNS answer in between (documented in SECURITY.md).

## Alternatives
- **Check only in the Flask routes:** misses the bot and playlist entries.
- **Route all downloads through a filtering proxy:** stops redirects too, but
  is a large change for yt-dlp and ffmpeg, which make many requests each.
