# Security policy

Video Downloader runs on your own computer and is reachable from your Wi-Fi
(so your phone can use it), from a public link when started with `--tunnel`,
and through a Telegram bot. This page says what protects it, what you need to
do, and how to report a problem.

## Supported versions

Only the latest version on `main` gets security fixes. Update with
`git pull`, then `pip install -r requirements.txt` in `app/`, and restart.

## Reporting a vulnerability

Please **don't open a public issue**. Use GitHub's private reporting: the
repository's **Security** tab → **Report a vulnerability**. Include the steps
to reproduce, what an attacker could do, and the version (page footer or
[CHANGELOG.md](CHANGELOG.md)).

You can expect a first reply within 7 days. A confirmed problem is fixed in a
new version, and the changelog's **Security** section credits you unless
you'd rather stay anonymous.

## What could go wrong, and what stops it

| Threat | Protection |
|---|---|
| **Someone else on your Wi-Fi, or anyone with the tunnel link, uses your Mac** to download, sees your downloads or deletes them | Every device but the Mac itself needs the **access code** ([`app/access.py`](app/access.py)). Locked devices get the code page; every other route answers `401`. Tunnel traffic arrives through localhost but carries proxy headers, so it is never mistaken for the Mac. |
| **Guessing the code** | A random 16-character code by default, compared in constant time; 10 wrong codes lock a device out for 15 minutes. A LAN device can't dodge the limit with fake proxy headers. |
| **Stealing the unlock** | The cookie holds a keyed hash, never the code, and is `HttpOnly` and `SameSite=Strict`. The phone link's `?code=` is removed from the address bar straight away. |
| **Another website starting downloads** through your browser (CSRF) | `POST` and `DELETE` from the Mac are refused when they come from another site's page; other devices' cookies are never sent cross-site. |
| **Using your Mac to reach your own network** (SSRF): links to the router, `localhost` or cloud metadata | [`app/linkcheck.py`](app/linkcheck.py) allows only `http(s)` links to public addresses, including names that resolve privately and old number forms. It runs inside the downloader, so the page, batches and the bot are all covered. |
| **Photo links leading elsewhere** | Albums are read only from `facebook.com`, also after a share link's redirect, and photos fetched only from `*.fbcdn.net` over HTTPS, without following redirects, as images of at most 50 MB. Album titles are cleaned before naming the zip. |
| **Face data leaking or lingering** | Faces are compared on this computer only. The uploaded face photos are deleted once read and the numbers made from them once the search ends (a paused or failed job keeps the numbers until it's continued or deleted, 24 hours at most). They're never sent to the page. Models are pinned by SHA-256. |
| **Script injection** through a video title or file name | The page puts titles and errors in as text (`textContent` / `innerText`), never HTML, and a strict **Content Security Policy** allows only the app's own script, with no inline scripts or handlers, connections only to this server, and no framing. |
| **A compromised third-party script** | No scripts load from other servers. Tailwind's CSS is built into the app instead of its CDN script. |
| **Reading other files on the Mac** | Files are only served from a job's own folder by name (`send_from_directory`), and job IDs are random 128-bit values. |
| **Strangers using the Telegram bot** | The bot answers only accounts in `ALLOWED_USERS`; an empty list lets nobody in. |
| **Huge requests** | Bodies over 1 MB are refused; batches take at most 50 links; at most 2 downloads and 1 photo album run at once, and an album stops at 1,000 photos; new downloads stop when the disk has under 2 GB free. |
| **Vulnerable packages** | Versions are pinned in `requirements.txt` and checked with `pip-audit`. |

## Your part

- **Keep the access code private.** Anyone with it can use the downloader
  as if they were you. To lock every device out, delete
  `~/Library/Application Support/Video Downloader/access-code` (or change
  `ACCESS_CODE` in `app/.env`) and restart.
- **Only start `--tunnel` when you need it, and stop it after.** The link is
  public; the access code is all that protects it.
- **`app/.env` and `app/cookies.txt` are secrets.** Both are git-ignored.
  `cookies.txt` logs into the account it came from: use a spare account.
- **Put your own Telegram ID in `ALLOWED_USERS`**, and nobody else's unless
  you trust them with your Mac's bandwidth.

## Known limits

- **Plain HTTP on the Wi-Fi.** On your home network the page and the unlock
  cookie travel unencrypted. Someone able to watch your Wi-Fi traffic could
  copy the cookie. The tunnel link uses HTTPS.
- **Redirects and DNS changes after the link check.** A public site could
  redirect, or change its DNS answer, to a private address after
  `linkcheck.py` has passed it. That needs a site set up for the purpose,
  and still only reveals what yt-dlp can read as a video page.
- **Pillow CVE-2026-137940** has no fix yet. It is in `ImageMath`, which the
  app doesn't use.
- **Downloads are for personal use.** Respect creators' rights and each
  site's terms.
