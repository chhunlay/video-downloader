# 0001: A server on your own computer, with an access code for other devices

**Status:** Accepted · 2026-12-24

## Context
Downloading and re-encoding needs yt-dlp, ffmpeg and disk space, and sites
treat home connections better than data centres. The owner also wants to
send links from a phone, and sometimes from outside the house (`--tunnel`).
Until 0.18.0 anyone on the same Wi-Fi, or anyone with the tunnel link, could
use the app, see its history and delete files.

## Decision
Run the app on the owner's computer, listening on the whole network. Requests
from the computer itself need nothing. Every other device must present an
access code once: by opening a phone link that includes it, or by typing it.
It then gets a 30-day `HttpOnly`, `SameSite=Strict` cookie holding a keyed
hash of the code. The code is random by default and kept in an owner-only file.

## Consequences
- The phone flow stays one tap after a one-time unlock, and the tunnel link
  is no longer an open door.
- Proxy headers decide that tunnel traffic (which arrives from localhost)
  is *not* local, so cloudflared can't be used to skip the code.
- On home Wi-Fi the cookie travels over plain HTTP (see SECURITY.md).
- Each host name (`<mac>.local` or the IP address) needs its own unlock,
  because cookies are per host.

## Alternatives
- **User accounts and passwords:** more to build and remember for a
  one-person tool.
- **Listen on localhost only:** safest, but no phone use.
- **HTTP Basic auth:** browsers handle it poorly on phones and Share Sheet
  shortcuts, and it sends the secret with every request.
