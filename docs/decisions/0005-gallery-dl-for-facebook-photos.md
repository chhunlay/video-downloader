# 0005: Use gallery-dl for Facebook photos, without logging in

**Status:** Accepted · 2026-12-27

## Context
yt-dlp only handles video. Facebook has no public API for other people's
albums, and its pages change often.

## Decision
Read albums with gallery-dl's Facebook extractor, used as a library inside
this app (`facebook_photos.py`), for public photos only: no cookies or login.

## Consequences
- Facebook's changes are fixed by updating one package.
- Photos are found one page at a time, about one a second.
- Facebook can block viewing for a while, so albums pause and continue.
- Private albums, groups and friends' photos don't work. Using a login could
  get the account restricted.
- `facebook_photos.py` extends gallery-dl's own classes, so the version is
  pinned and an update needs a real album test.
- gallery-dl is licensed GPL-2.0-only. That's fine for running the app
  yourself; giving others a packaged app (the Windows `.exe`) that includes it
  means following the GPL's terms.

## Alternatives
- **Our own page reader:** the same work, and ours to fix every time.
- **Running gallery-dl as a separate command:** no per-photo progress, and
  harder to cancel and continue.
