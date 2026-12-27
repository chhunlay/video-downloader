# HTTP API

The routes the page (`app/static/script.js`) uses. They're served by
`app/app.py` on port **5050** (`desktop_app.py` uses a free local port).

## Access

- From **this Mac** (`127.0.0.1` / `::1` with no proxy headers): no code.
  `POST` and `DELETE` with an `Origin` header must come from a local origin,
  or they get `403`.
- From **any other device or the tunnel**: unlock first, by opening
  `/?code=<code>` (redirects to the same address without `code`) or posting
  the code form to `/unlock`. Both set the `vd_access` cookie for 30 days.
  Without it, `GET /` returns the code page (`401`) and every other route
  returns `401 {"error": "Enter the access code first"}`. `/static/*` is
  always open.
- Bodies over 1 MB get `413`. Every response carries the Content Security
  Policy and security headers ([SECURITY.md](../SECURITY.md)).

## Routes

| Method | Path | Does |
|---|---|---|
| `GET` | `/` | The page. `?url=<link>` or `?text=<shared text>` loads a preview straight away. |
| `POST` | `/unlock` | Form `code`, optional `next` (a path on this app). `302` to `next` on success; the code page with `401`, or `429` after 10 wrong codes in 15 minutes. |
| `POST` | `/info` | Form `url`. The preview: see below. |
| `POST` | `/download` | Starts a download. `200 {"job_id"}`, `400 {"error"}` for bad input, `503` when the disk has under 2 GB free. |
| `POST` | `/jobs/lookup` | JSON `{"ids": [...]}`, at most 100. `{"jobs": {id: job or null}}`; `null` means deleted or expired. The page sends its unfinished ids every second. |
| `POST` | `/jobs/<job_id>/continue` | Goes on with a `paused` or `interrupted` photo album. `204`, or `409 {"error"}` when it can't be. |
| `POST` | `/jobs/<job_id>/finish` | Zips the photos such an album already has. `204` or `409`. |
| `GET` | `/jobs/<job_id>/photos/<name>` | A small JPEG of a photo in the job's `matches`, else `404`. |
| `POST` | `/jobs/<job_id>/select` | JSON `{"photos": [names from matches]}` or `{"all": true}`. Zips them. `204`, `400` for a bad pick, `409` when the job isn't in `review`. |
| `DELETE` | `/jobs/<job_id>` | Deletes a job and its files. `204`, or `404`. |
| `GET` | `/files/<job_id>/<name>` | Sends one of the job's files as a download. `404` for unknown jobs or names. |
| `GET` | `/stats` | `{"total", "this_week", "video_percent", "audio_percent", "photos_percent", "top_site", "total_bytes"}` |
| `GET` | `/yt-dlp-update` | `{"latest": null}`, or `{"installed", "latest", "command"}` when a newer yt-dlp is out. Always `null` for other devices and in the Windows app. |

### `POST /info`

Form field `url`. Success:

```json
{
  "title": "Me at the zoo", "uploader": "jawed", "site": "YouTube",
  "thumbnail": "https://i.ytimg.com/...", "duration": 19, "width": 320, "height": 240,
  "resolutions": [[240, "922.3KB"], [144, "492.7KB"]],
  "subtitles": [{"code": "en", "name": "English", "auto": true, "translated": false}]
}
```

Otherwise `{"error": "<plain sentence>"}`, e.g. *This video is private*,
*Links to private or local addresses aren't allowed*, or the playlist hint
for a playlist link.

### `POST /download`

| Field | Values |
|---|---|
| `type` | `video`, `audio` or `tiktok` (no watermark) |
| `mode` | `single` (default), `batch`, or `photos` (only `url` is used: a Facebook album, post or photo) |
| `url` | The link (single) |
| `urls` | Up to 50 links or a playlist link, one per line (batch) |
| `resolution` | Max height in pixels, e.g. `720`; empty for the best |
| `audio_quality` | `128`, `192` (default), `320` or `m4a` |
| `who`, `faces` | Photos only: `who=person` with 1 to 5 image files as `faces` (multipart, 1 MB in all) searches the album for that person |
| `trim_start`, `trim_end` | `90`, `1:30` or `1:02:03`; single only |
| `sub_mode`, `sub_lang` | `off` (default), `srt` or `burn`, and a language code like `en` or `zh-Hans`; single only |

### The job

```json
{
  "id": "07d60417284145879cce267793497f44", "kind": "single", "dtype": "audio",
  "status": "downloading", "percent": 42,
  "downloaded_bytes": 1048576, "total_bytes": 2500000, "speed": 4200000, "eta": 3,
  "title": "Me at the zoo", "files": [], "error": null,
  "item_index": 0, "item_count": 1, "failed_items": [], "note": null, "matches": null,
  "created": 1766587000.0, "saved_locally": false
}
```

`status` goes `queued` → `downloading` → (`zipping` for batches) → `done`,
`error` or `interrupted` (the server stopped). `files` lists names for
`/files/<id>/<name>` once done; `failed_items` lists `{"url", "error"}` for
batch links or photos that failed.

Photo albums (`kind` and `dtype` `photos`) can also be `paused`, with the
reason in `note`. `item_index` is the number of photos saved and `item_count`
how many Facebook lists (`0` when unknown). A finished album's `note` says
when photos are missing. A search for one person adds `preparing`, `checking`
and `review`, which waits for `/select` with
`matches` = `{"match": [names], "unsure": [names]}`.
