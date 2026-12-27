"""Flask web front-end for downloader.py."""

import argparse
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

import requests
import yt_dlp
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, send_from_directory

import access
import facebook_photos
import faces
from linkcheck import BlockedLink, check_public_link

from downloader import (
    AUDIO_QUALITIES,
    download_media,
    expand_batch,
    get_resolutions_with_sizes,
    get_subtitle_languages,
    get_video_info,
    is_subtitle_progress,
    parse_timestamp,
    site_name,
    subtitle_path_for,
    validate_trim,
)
import stats
import ytdlp_update
from jobs import JobStore
from version import __version__

app = Flask(__name__)
# Forms and JSON here are small; refuse anything bigger before reading it
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024

# Working folder for downloads until the browser saves them (kept 24 h). Outside
# the project so nothing piles up in it: the user cache on macOS, else temp.
_CACHE_ROOT = (os.path.expanduser("~/Library/Caches") if sys.platform == "darwin"
               else tempfile.gettempdir())
DOWNLOAD_DIR = os.path.join(_CACHE_ROOT, "Video Downloader")

store = JobStore(DOWNLOAD_DIR)

STATS_FILE = stats.STATS_FILE

# Other devices need this code; kept next to the stats so it survives restarts
ACCESS_CODE = access.load_or_create_code(os.path.join(os.path.dirname(STATS_FILE), "access-code"))


def not_a_poll(record):
    """Keeps the page's once-a-second progress checks out of the request log, unless one fails."""
    message = record.getMessage()
    return not ("POST /jobs/lookup" in message and '" 200 ' in message)


logging.getLogger("werkzeug").addFilter(not_a_poll)

DTYPES = ("video", "audio", "tiktok")
SUBTITLE_MODES = ("srt", "burn")
LOOKUP_LIMIT = 100

# Language codes like "en", "en-US", "zh-Hans", "km-orig". yt-dlp treats the
# code as a regex and the code is part of the .srt file name, so nothing else is allowed.
_SUB_LANG_RE = re.compile(r"[A-Za-z0-9]{1,8}(-[A-Za-z0-9]{1,10})*")

# At most this many downloads run at once; the rest wait as "queued"
JOB_SLOTS = threading.BoundedSemaphore(2)
# Albums take many minutes, so they never make a video wait; one at a time also
# keeps Facebook from seeing too many requests
PHOTO_SLOTS = threading.BoundedSemaphore(1)
MAX_PHOTOS = 1000
MAX_FACE_PHOTOS = 5

# New downloads are refused below this much free disk space
MIN_FREE_BYTES = 2 * 1024 ** 3

# 0.10.0 moved local downloads here; still read so those history entries keep working
SAVE_DIR = os.path.expanduser("~/Downloads")

# yt-dlp prefixes errors with "ERROR: " and often "[site] video-id: "
_ERROR_PREFIX_RE = re.compile(r"^(ERROR:\s*)?(\[[^\]]+\]\s*[^:\s]+:\s*)?")


def clean_error(e):
    """
    Turns an exception into a short message for the page.

    Parameters:
    e (Exception): The error.

    Returns:
    str: The message without yt-dlp's "ERROR: [site] id:" prefix.
    """
    return _ERROR_PREFIX_RE.sub("", str(e), count=1).strip() or "Download failed"


# Sites like Vimeo and Reddit only serve logged-in users; cookies.txt fixes it
LOGIN_NEEDED = "This site needs you to be logged in. Add your cookies (see README)"

# Common yt-dlp errors, as (text found in the lowercased error, plain message)
_FRIENDLY_ERRORS = (
    ("private video", "This video is private"),
    ("confirm your age", "This video is age-restricted"),
    ("only works when logged-in", LOGIN_NEEDED),
    ("authentication is required", LOGIN_NEEDED),
    ("login required", LOGIN_NEEDED),
    ("no video could be found", "This post has no video"),
    ("unsupported url", "This site isn't supported"),
    ("video unavailable", "This video is unavailable"),
    ("this video is unavailable", "This video is unavailable"),
    ("unable to download webpage", "Couldn't reach the site. Check the link or try again"),
    ("failed to resolve", "Couldn't reach the site. Check the link or try again"),
    ("timed out", "Couldn't reach the site. Check the link or try again"),
    ("http error 403", "The site refused the download. Try again in a moment"),
    ("requested format is not available", "That quality isn't available for this video"),
)


def friendly_error(e, fallback=None):
    """
    Turns an exception into a plain sentence for the page.

    Parameters:
    e (Exception): The error.
    fallback (str/None): Message for unrecognised errors; None keeps the cleaned error text.

    Returns:
    str: e.g. "This video is private".
    """
    if isinstance(e, BlockedLink):
        return str(e)
    message = str(e).lower()
    for hint, text in _FRIENDLY_ERRORS:
        if hint in message:
            return text
    return fallback or clean_error(e)


def finish_job(job_id, paths, **fields):
    """
    Marks a job done with its finished files, ready for the browser to fetch.

    Parameters:
    job_id (str): The job.
    paths (list): Paths of the finished files, main file first.
    **fields: Extra job fields to set (e.g. title).
    """
    if store.get(job_id) is None:
        return
    store.update(job_id, status="done", percent=100,
                 files=[os.path.basename(p) for p in paths], **fields)


def parse_download_form(form):
    """
    Validates the /download form.

    Parameters:
    form (werkzeug.datastructures.MultiDict): The posted form.

    Returns:
    dict: {"mode", "dtype", "url" or "urls", "options"}; options holds
    resolution, audio_quality, trim and subtitles (trim and subtitles are
    always None in batch mode), or the url and whether to look for one person, for photos.

    Raises:
    ValueError: With a message for the page when a field is invalid.
    """
    dtype = form.get("type")
    if form.get("mode") == "photos":
        url = (form.get("url") or "").strip()
        if not url:
            raise ValueError("Paste a link first")
        facebook_photos.check_link(url)
        person = form.get("who") == "person"
        return {"mode": "photos", "dtype": "photos", "url": url, "options": {"url": url, "person": person}}
    if dtype not in DTYPES:
        raise ValueError("Unknown download type")

    resolution = (form.get("resolution") or "").strip() or None
    if resolution and not resolution.isdigit():
        raise ValueError("Invalid resolution")

    audio_quality = form.get("audio_quality") or "192"
    if audio_quality not in AUDIO_QUALITIES:
        raise ValueError("Unknown audio quality")

    if form.get("mode") == "batch":
        # Videos differ in length and languages, so batches skip trim and subtitles
        return {
            "mode": "batch",
            "dtype": dtype,
            "urls": expand_batch(form.get("urls")),
            "options": {
                "resolution": resolution,
                "audio_quality": audio_quality,
                "trim": None,
                "subtitles": None,
            },
        }

    url = (form.get("url") or "").strip()
    if not url:
        raise ValueError("Paste a link first")
    check_public_link(url)

    # The real length is unknown here; yt-dlp stops at the end of the video
    trim = validate_trim(
        parse_timestamp(form.get("trim_start")), parse_timestamp(form.get("trim_end")), None
    )

    sub_mode = form.get("sub_mode") or "off"
    sub_lang = (form.get("sub_lang") or "").strip()
    subtitles = None
    if sub_mode != "off":
        if sub_mode not in SUBTITLE_MODES:
            raise ValueError("Unknown subtitle option")
        if not sub_lang:
            raise ValueError("Pick a subtitle language")
        # "all" is a yt-dlp keyword that would fetch every language
        if not _SUB_LANG_RE.fullmatch(sub_lang) or sub_lang.lower() == "all":
            raise ValueError("Unknown subtitle language")
        subtitles = {"lang": sub_lang, "mode": sub_mode}

    return {
        "mode": "single",
        "dtype": dtype,
        "url": url,
        "options": {
            "resolution": resolution,
            "audio_quality": audio_quality,
            "trim": trim,
            "subtitles": subtitles,
        },
    }


# Share of the bar for downloading; merging and re-encoding fill the rest
DOWNLOAD_SHARE = 90

# Seconds between saves when only the bytes or speed changed
DETAIL_SAVE_INTERVAL = 0.5


def make_job_hook(job_id, item_index=0, item_count=1):
    """
    Builds a progress hook that reports yt-dlp and re-encode progress to a job.

    One bar covers the whole job: downloading fills 0-90% by bytes across every
    part (video and audio come separately), then merging and re-encoding fill
    the rest, so the bar never jumps back. For batches the item's percent is
    turned into the whole batch's percent. Byte-only changes are saved at most
    every DETAIL_SAVE_INTERVAL seconds.

    Parameters:
    job_id (str): The job to update.
    item_index (int): Position of this item in the batch, from 0.
    item_count (int): Number of items in the batch.

    Returns:
    callable: A hook for download_media's progress_hook.
    """
    plan = {"sizes": [None], "part": 0, "done_bytes": 0}
    last = {"status": None, "percent": 0, "saved_at": None}
    no_details = {"downloaded_bytes": None, "total_bytes": None, "speed": None, "eta": None}

    def download_progress(d):
        # The current part's share of the bar, and the whole job's bytes
        sizes, part = plan["sizes"], min(plan["part"], len(plan["sizes"]) - 1)
        weights = sizes if all(sizes) else [1] * len(sizes)
        part_total = d.get("total_bytes") or d.get("total_bytes_estimate")
        part_done = d.get("downloaded_bytes") or 0
        fraction = min(part_done / part_total, 1) if part_total else 0
        done_share = sum(weights[:part]) + fraction * weights[part]
        percent = int(done_share / sum(weights) * DOWNLOAD_SHARE)

        # Totals and time left only when every part's size is known
        downloaded = plan["done_bytes"] + part_done
        rest = sizes[part + 1:]
        total = plan["done_bytes"] + part_total + sum(rest) if part_total and all(rest) else None
        speed = d.get("speed")
        eta = (total - downloaded) / speed if total and speed else None
        details = {
            "downloaded_bytes": downloaded,
            "total_bytes": total,
            "speed": int(speed) if speed else None,
            "eta": max(int(round(eta)), 0) if eta is not None else None,
        }
        return percent, details

    def hook(d):
        # A deleted job stops its download at the next progress update
        if store.get(job_id) is None:
            raise yt_dlp.utils.DownloadCancelled("Job deleted")
        if is_subtitle_progress(d):
            return

        # Map the event to a status, a 0-100 item percent and live details
        details = no_details
        if d["status"] == "plan":
            plan.update(sizes=list(d["part_sizes"]) or [None], part=0, done_bytes=0)
            return
        if d["status"] == "downloading":
            # Every part is done; a late report must not pull the bar back
            if plan["part"] >= len(plan["sizes"]):
                return
            status = "downloading"
            percent, details = download_progress(d)
            percent = max(percent, last["percent"]) if last["status"] == "downloading" else percent
        elif d["status"] == "finished":
            # One part is done; the job is only processing after the last one
            sizes = plan["sizes"]
            plan["done_bytes"] += d.get("downloaded_bytes") or d.get("total_bytes") or (
                sizes[min(plan["part"], len(sizes) - 1)] or 0)
            plan["part"] += 1
            if plan["part"] < len(sizes):
                return
            status, percent = "processing", DOWNLOAD_SHARE
        elif d["status"] == "normalizing":
            status = "optimizing"
            percent = DOWNLOAD_SHARE + int(d.get("percent", 0) * (100 - DOWNLOAD_SHARE) / 100)
        else:
            return

        # Save on a new status or percent, and byte-only changes twice a second
        now = time.monotonic()
        changed = (status, percent) != (last["status"], last["percent"])
        due = last["saved_at"] is None or now - last["saved_at"] >= DETAIL_SAVE_INTERVAL
        if not changed and not (details is not no_details and due):
            return
        last.update(status=status, percent=percent, saved_at=now)
        overall = int((item_index + percent / 100) / item_count * 100)
        store.update(job_id, status=status, percent=overall, **details)

    return hook


def run_single(job_id, url):
    """
    Downloads one link into its job folder, reporting through the job.

    Parameters:
    job_id (str): The job to run.
    url (str): The video link.
    """
    job = store.get(job_id)
    if job is None:
        return
    options = job.options
    store.update(job_id, status="downloading")
    try:
        trim = options.get("trim")
        path = download_media(
            url, job.dtype, store.folder(job_id),
            progress_hook=make_job_hook(job_id),
            resolution=options.get("resolution"),
            audio_quality=options.get("audio_quality", "192"),
            trim=tuple(trim) if trim else None,
            subtitles=options.get("subtitles"),
        )
        paths = [path]
        subtitles = options.get("subtitles")
        if subtitles and os.path.exists(subtitle_path_for(path, subtitles["lang"])):
            paths.append(subtitle_path_for(path, subtitles["lang"]))
        # Counted first, so the page reads the new total once it sees "done"
        stats.count_download(STATS_FILE, url, job.dtype, os.path.getsize(path))
        finish_job(job_id, paths, title=os.path.splitext(os.path.basename(path))[0])
    except Exception as e:
        store.update(job_id, status="error", error=friendly_error(e))


def run_batch(job_id, urls):
    """
    Downloads each link in turn, then zips the results into one file.

    Each item gets its own numbered sub-folder, so videos with the same title
    don't overwrite each other; the numbers keep the playlist order in the zip.
    Failed items are skipped and listed in failed_items.

    Parameters:
    job_id (str): The batch job.
    urls (list): The video links.
    """
    job = store.get(job_id)
    if job is None:
        return
    options = job.options
    folder = store.folder(job_id)
    store.update(job_id, status="downloading", item_count=len(urls),
                 title=f"Batch ({len(urls)} items)")

    downloaded = []  # (path, name in zip, link, size)
    failed = []
    for index, url in enumerate(urls):
        if store.get(job_id) is None:
            return  # deleted; run_job removes the folder
        store.update(job_id, item_index=index)
        item_folder = os.path.join(folder, f"{index + 1:02d}")
        os.makedirs(item_folder, exist_ok=True)
        try:
            path = download_media(
                url, job.dtype, item_folder,
                progress_hook=make_job_hook(job_id, index, len(urls)),
                resolution=options.get("resolution"),
                audio_quality=options.get("audio_quality", "192"),
                trim=None,
                subtitles=None,
            )
            downloaded.append((path, f"{index + 1:02d} - {os.path.basename(path)}", url,
                               os.path.getsize(path)))
        except Exception as e:
            failed.append({"url": url, "error": friendly_error(e)})
            store.update(job_id, failed_items=list(failed))

    if store.get(job_id) is None:
        return
    if not downloaded:
        store.update(job_id, status="error", error="None of the links could be downloaded")
        return

    store.update(job_id, status="zipping")
    zip_name = f"batch-{job_id[:8]}.zip"
    try:
        # Media is already compressed, so store it as-is
        with zipfile.ZipFile(os.path.join(folder, zip_name), "w", zipfile.ZIP_STORED) as z:
            for path, arcname, *_ in downloaded:
                z.write(path, arcname)
    except Exception as e:
        store.update(job_id, status="error", error=friendly_error(e))
        return
    finally:
        for index in range(len(urls)):
            shutil.rmtree(os.path.join(folder, f"{index + 1:02d}"), ignore_errors=True)

    for _, _, url, size in downloaded:
        stats.count_download(STATS_FILE, url, job.dtype, size)
    finish_job(job_id, [os.path.join(folder, zip_name)])


def _person_folder(job_id):
    """Where the uploaded photos of the person wait until they've been read."""
    return os.path.join(store.folder(job_id), "person")


def _read_person(job_id):
    """
    Turns the uploaded face photos into the numbers to search for, and deletes the photos.

    Parameters:
    job_id (str): The photos job.

    Raises:
    faces.FaceError: When the photos can't be used.
    """
    job = store.update(job_id, status="preparing")
    folder = _person_folder(job_id)
    if job is None or not os.path.isdir(folder):
        return
    try:
        person = faces.FaceFinder().person([os.path.join(folder, name) for name in sorted(os.listdir(folder))])
        store.update(job_id, options={**job.options, "faces": person})
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def find_person(job_id, note=None):
    """
    Looks for the person in the album's saved photos, then waits for the user to check the result.

    The numbers describing the face are deleted as soon as the search is over.

    Parameters:
    job_id (str): The photos job.
    note (str/None): What to tell the user about missing photos.
    """
    job = store.update(job_id, status="checking", percent=0)
    if job is None:
        return
    folder = os.path.join(store.folder(job_id), "photos")
    matches = {"match": [], "unsure": []}
    unreadable = 0
    try:
        finder = faces.FaceFinder()
        names = _saved_photos(folder)
        for index, name in enumerate(names):
            if store.get(job_id) is None:
                return  # deleted
            try:
                found = finder.faces(faces.open_photo(os.path.join(folder, name)))
            except faces.FaceError:
                unreadable += 1
                continue
            alike = faces.similarity(job.options["faces"], found)
            if alike >= faces.UNSURE:
                matches["match" if alike >= faces.MATCH else "unsure"].append(name)
            store.update(job_id, percent=int((index + 1) * 100 / len(names)))
    except Exception as e:
        print("Face search failed:", e)
        message = str(e) if isinstance(e, faces.FaceError) else "The face search stopped. Try continuing"
        store.update(job_id, status="paused", note=message)
        return
    if unreadable:
        note = " · ".join(filter(None, [note, f"{unreadable} photo{'' if unreadable == 1 else 's'} couldn't be checked"]))
    options = {key: value for key, value in job.options.items() if key != "faces"}
    store.update(job_id, status="review", percent=100, matches=matches, note=note, options=options,
                 created=time.time())  # 24 hours to look at the result


def finish_photos(job_id, note=None):
    """Ends an album: searches it for the person if one was given, else zips everything."""
    job = store.get(job_id)
    if job is not None and job.options.get("person"):
        find_person(job_id, note)
    else:
        zip_photos(job_id, note)


def _saved_photos(folder):
    """The album's finished photo files, in album order (their names start with the position)."""
    names = os.listdir(folder) if os.path.isdir(folder) else []
    return sorted(name for name in names if not name.endswith(".part"))


def run_photos(job_id, url):
    """
    Saves an album's photos one by one, then zips them.

    When Facebook stops showing photos, or the connection is lost, the job is
    paused with what it has. Running it again goes on from the last photo.

    Parameters:
    job_id (str): The photos job.
    url (str): The album, post or photo link.
    """
    job = store.get(job_id)
    if job is None:
        return
    if job.options.get("person") and not job.options.get("faces"):
        # Before the album, so a bad face photo is known in seconds and not after 20 minutes
        try:
            _read_person(job_id)
        except Exception as e:
            print("Reading the face photos failed:", e)
            store.update(job_id, status="error", error=str(e) if isinstance(e, faces.FaceError)
                         else "Couldn't read the face photos")
            return
        if store.get(job_id) is None:
            return
    folder = os.path.join(store.folder(job_id), "photos")
    os.makedirs(folder, exist_ok=True)
    store.update(job_id, status="downloading")
    known = {os.path.splitext(name)[0].split("_", 1)[1] for name in _saved_photos(folder)}
    count = len(known)
    failed = list(job.failed_items)
    last = job.options.get("last") if count else None
    total = job.item_count if count else 0
    note = None

    try:
        while True:
            before = count
            album = facebook_photos.Album(url, resume=tuple(last) if last else None, known=known)
            for photo in album:
                if store.get(job_id) is None:
                    return  # deleted; run_job removes the folder
                if count >= MAX_PHOTOS:
                    note = f"Stopped at {MAX_PHOTOS} photos, the most for one download"
                    break
                if shutil.disk_usage(store.root_dir).free < MIN_FREE_BYTES:
                    raise facebook_photos.AlbumStopped("The disk is almost full. Free some space, then continue")
                total = total or album.total or 0
                name = f"{count + 1:04d}_{photo['id']}.{photo['extension']}"
                try:
                    facebook_photos.save_photo(photo["url"], os.path.join(folder, name))
                except (requests.ConnectionError, requests.Timeout) as e:
                    # Offline: pausing keeps this photo for later, skipping would lose it
                    raise facebook_photos.AlbumStopped(facebook_photos.UNREACHABLE) from e
                except (OSError, ValueError):
                    link = f"https://www.facebook.com/photo/?fbid={photo['id']}"
                    # Looking again, or continuing, can meet the same photo twice
                    if all(item["url"] != link for item in failed):
                        failed.append({"url": link, "error": "Couldn't save this photo"})
                    store.update(job_id, failed_items=list(failed))
                    continue
                count += 1
                known.add(photo["id"])
                last = [photo["id"], photo["set_id"]]
                store.update(job_id, title=job.title or photo["title"] or "Facebook photos",
                             item_index=count, item_count=max(total, count) if total else 0,
                             percent=min(int(count * 95 / total), 95) if total else 0,
                             options={**job.options, "last": last})
            # Facebook sometimes ends an album early: look again from the last photo until nothing new comes
            if note or count == before or count + len(failed) >= total:
                break
    except facebook_photos.AlbumStopped as e:
        if count:
            store.update(job_id, status="paused", note=str(e))
        else:
            store.update(job_id, status="error", error=str(e))
        return
    except Exception as e:
        print("Album download failed:", e)
        if count:
            store.update(job_id, status="paused", note="Something went wrong. Try continuing")
        else:
            store.update(job_id, status="error", error=friendly_error(e))
        return

    if not count:
        store.update(job_id, status="error", error="None of the photos could be saved")
        return
    if not note and count + len(failed) < min(total, MAX_PHOTOS):
        # Never pass off a short album as complete
        note = f"Facebook lists {total}; the rest may be videos or not public"
    elif not note and not total:
        note = "Facebook didn't say how many there are, so some may be missing"
    finish_photos(job_id, note)


def zip_photos(job_id, note=None, only=None):
    """
    Zips the photos an album job has saved and finishes the job.

    Parameters:
    job_id (str): The photos job.
    note (str/None): What to tell the user about missing photos.
    only (set/None): The file names to include; None for all.
    """
    job = store.update(job_id, status="zipping")
    if job is None:
        return
    folder = os.path.join(store.folder(job_id), "photos")
    # Album titles are other people's text: keep only what's safe in a file name on any system
    title = re.sub(r'[\x00-\x1f\\/:*?"<>|]+', " ", job.title or "").strip(" .")[:80].strip()
    title = (title or "Facebook photos") + (" (one person)" if only else "")
    path = os.path.join(store.folder(job_id), f"{title}.zip")
    names = [name for name in _saved_photos(folder) if only is None or name in only]
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
            for name in names:
                z.write(os.path.join(folder, name), name)
    except Exception as e:
        print("Zipping photos failed:", e)
        if os.path.exists(path):
            os.remove(path)
        # The photos are still there, so the zip can be tried again
        store.update(job_id, status="review" if job.matches else "paused", note="Couldn't make the zip. Check the free disk space")
        return
    stats.count_download(STATS_FILE, job.options["url"], "photos", os.path.getsize(path))
    finish_job(job_id, [path], note=note, matches=None, **({"item_index": len(names)} if only else {}))
    shutil.rmtree(folder, ignore_errors=True)


def run_job(worker, job_id, target):
    """
    Runs a worker once a download slot is free, then tidies up if the job was deleted meanwhile.

    Parameters:
    worker (callable): run_single, run_batch or run_photos.
    job_id (str): The job.
    target (str/list): The link (single) or links (batch).
    """
    try:
        with PHOTO_SLOTS if worker is run_photos else JOB_SLOTS:
            worker(job_id, target)
    finally:
        # yt-dlp recreates its output folder, so a deleted job can leave one behind
        if store.get(job_id) is None:
            shutil.rmtree(store.folder(job_id), ignore_errors=True)


# What the page may load: only its own scripts and styles, Google Fonts, and
# video thumbnails from any https site. No inline scripts or handlers run, so
# text from a video title could never execute even if it got into the HTML.
CONTENT_SECURITY_POLICY = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' https://fonts.googleapis.com",
    "font-src https://fonts.gstatic.com",
    "img-src 'self' https: data:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


@app.after_request
def add_security_headers(response):
    """
    Adds the security headers to every response.

    Parameters:
    response (flask.Response): The response.

    Returns:
    flask.Response: The same response.
    """
    response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    # Thumbnails load from video sites; send them only this server's origin, never the page path
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


def _locked_page(error=None, status=401, next_path="/"):
    """The page asking another device for the access code; next_path is where to go after."""
    return render_template("locked.html", error=error, version=__version__,
                           next_path=access.safe_next(next_path)), status


@app.before_request
def require_access():
    """
    Keeps other devices out until they have the access code, and blocks other websites' requests.

    This Mac needs no code. Another device (Wi-Fi or tunnel) gets the code
    page until it opens the phone link (/?code=...) or types the code, which
    sets a 30-day cookie. Static files stay open so the code page can load.

    Returns:
    Response/None: A refusal, a redirect after unlocking, or None to continue.
    """
    if access.is_this_mac(request):
        # A web page on another site can make the browser post here (CSRF); only our own pages may
        origin = request.headers.get("Origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
            host = urlsplit(origin).hostname or ""
            if host not in ("localhost", "127.0.0.1", "::1"):
                return jsonify({"error": "Requests from other websites aren't allowed"}), 403
        return None

    if request.path.startswith("/static/") or request.endpoint == "unlock":
        return None

    code = request.args.get("code")
    if code is not None and request.method == "GET":
        key = access.client_key(request)
        if access.is_blocked(key):
            return _locked_page("Too many wrong codes. Wait 15 minutes, then try again.", 429)
        if not access.code_matches(code, ACCESS_CODE):
            access.record_failure(key)
            return _locked_page("That code is wrong.")
        # Redirect so the code doesn't stay in the address bar or history; keep a shared ?text=
        response = redirect(access.without_code(request.path, request.args))
        _set_unlock_cookie(response)
        return response

    if access.is_unlocked(request, ACCESS_CODE):
        return None
    if request.path == "/" and request.method == "GET":
        return _locked_page(next_path=request.full_path.rstrip("?"))
    return jsonify({"error": "Enter the access code first"}), 401


def _set_unlock_cookie(response):
    """Marks this device as let in for 30 days; the cookie holds a hash, never the code."""
    secure = request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"
    response.set_cookie(access.COOKIE, access.cookie_value(ACCESS_CODE), max_age=access.COOKIE_DAYS * 86400,
                        httponly=True, samesite="Strict", secure=secure)


@app.route("/unlock", methods=["POST"])
def unlock():
    """
    Checks the code typed into the code page.

    Returns:
    Response: A redirect to the app, the code page again (401), or 429 after too many wrong codes.
    """
    key = access.client_key(request)
    if access.is_blocked(key):
        return _locked_page("Too many wrong codes. Wait 15 minutes, then try again.", 429)
    if not access.code_matches(request.form.get("code"), ACCESS_CODE):
        access.record_failure(key)
        return _locked_page("That code is wrong. Check it on the Mac and try again.")
    response = redirect(access.safe_next(request.form.get("next")))
    _set_unlock_cookie(response)
    return response


@app.route("/")
def index():
    """
    Serves the main page.

    Returns:
    str: The rendered index.html, with the app version in the footer.
    """
    return render_template("index.html", version=__version__)


def phone_link_for_this_mac():
    """
    The link that lets a phone on the same Wi-Fi in, by this Mac's name. Printed in the
    terminal only: on the page, the code in it ended up in screenshots.

    The network address is only used when the computer has no .local name
    (e.g. Windows), so it normally never shows.

    Returns:
    str/None: The link with the access code, or None when there's no name or network.
    """
    host = access.local_hostname() or access.lan_address()
    return f"http://{host}:{PORT}/?code={ACCESS_CODE}" if host else None


@app.route("/download", methods=["POST"])
def download():
    """
    Validates the form and starts a download job in a background thread.

    Returns:
    Response: {"job_id": ...}, 400 {"error": ...} for invalid input, or 503
    when the server is low on disk space.
    """
    try:
        parsed = parse_download_form(request.form)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    if shutil.disk_usage(store.root_dir).free < MIN_FREE_BYTES:
        return jsonify({"error": "The server is low on disk space, try again later"}), 503

    face_photos = request.files.getlist("faces") if parsed["options"].get("person") else []
    if parsed["options"].get("person") and not 1 <= len(face_photos) <= MAX_FACE_PHOTOS:
        return jsonify({"error": f"Add 1 to {MAX_FACE_PHOTOS} photos of the person's face"}), 400

    job = store.create(parsed["mode"], parsed["dtype"], parsed["options"])
    for number, photo in enumerate(face_photos, 1):
        os.makedirs(_person_folder(job.id), exist_ok=True)
        photo.save(os.path.join(_person_folder(job.id), str(number)))
    if parsed["mode"] == "batch":
        worker, target = run_batch, parsed["urls"]
    elif parsed["mode"] == "photos":
        worker, target = run_photos, parsed["url"]
    else:
        worker, target = run_single, parsed["url"]
    threading.Thread(target=run_job, args=(worker, job.id, target)).start()
    return jsonify({"job_id": job.id})


@app.route("/stats")
def download_stats():
    """
    Returns the download counts shown under the page.

    Returns:
    Response: stats.summary() as JSON.
    """
    return jsonify(stats.summary(STATS_FILE))


@app.route("/yt-dlp-update")
def yt_dlp_update():
    """
    Tells the page when a newer yt-dlp is out.

    Only on this Mac: other devices can't run the command, and it shows folder
    names. Not in the packaged Windows app, which has no pip.

    Returns:
    Response: {"latest": None}, or the installed and latest versions and the command.
    """
    can_update = access.is_this_mac(request) and not getattr(sys, "frozen", False)
    latest = ytdlp_update.checker.newer_version() if can_update else None
    if not latest:
        return jsonify({"latest": None})
    return jsonify({"installed": ytdlp_update.installed_version(), "latest": latest,
                    "command": ytdlp_update.update_command()})


@app.route("/files/<job_id>/<path:name>")
def job_file(job_id, name):
    """
    Sends one of a job's files as a download.

    Jobs from 0.10.0 that were moved to ~/Downloads are served from there, but
    only the files they created; nothing else in Downloads is reachable.

    Parameters:
    job_id (str): The job id.
    name (str): File name inside the job folder.

    Returns:
    Response: The file, or 404 for unknown jobs or files.
    """
    job = store.get(job_id)
    if job is None or name == "job.json":
        abort(404)
    if job.saved_locally:
        if name not in job.files:
            abort(404)
        return send_from_directory(SAVE_DIR, name, as_attachment=True)
    return send_from_directory(store.folder(job_id), name, as_attachment=True)


@app.route("/jobs/lookup", methods=["POST"])
def jobs_lookup():
    """
    Reports the state of the jobs a browser remembers.

    Returns:
    Response: {"jobs": {id: job fields or null}}, or 400 for a bad request.
    """
    body = request.get_json(silent=True)
    ids = body.get("ids") if isinstance(body, dict) else None
    if not isinstance(ids, list) or len(ids) > LOOKUP_LIMIT:
        return jsonify({"error": f"Send a list of at most {LOOKUP_LIMIT} ids"}), 400

    result = {}
    for job_id in ids:
        if isinstance(job_id, str):
            job = store.get(job_id)
            result[job_id] = job.public() if job else None
    return jsonify({"jobs": result})


@app.route("/jobs/<job_id>", methods=["DELETE"])
def delete_job(job_id):
    """
    Deletes a job and its files.

    Parameters:
    job_id (str): The job id.

    Returns:
    Response: 204, or 404 if the job doesn't exist.
    """
    if not store.delete(job_id):
        abort(404)
    return "", 204


@app.route("/jobs/<job_id>/continue", methods=["POST"])
def continue_album(job_id):
    """
    Goes on with a paused or interrupted photo album from its last photo.

    Parameters:
    job_id (str): The job id.

    Returns:
    Response: 204, or 409 when there's nothing to continue.
    """
    if not store.reopen_album(job_id, "queued"):
        return jsonify({"error": "This album can't be continued"}), 409
    target = store.get(job_id).options["url"]
    threading.Thread(target=run_job, args=(run_photos, job_id, target)).start()
    return "", 204


@app.route("/jobs/<job_id>/finish", methods=["POST"])
def finish_album(job_id):
    """
    Zips the photos a paused or interrupted album already has, or searches them for the person.

    Parameters:
    job_id (str): The job id.

    Returns:
    Response: 204, or 409 when there are no photos to zip.
    """
    if not store.reopen_album(job_id, "zipping"):
        return jsonify({"error": "This album has no photos to save"}), 409
    threading.Thread(target=finish_photos, args=(job_id, "Not the whole album")).start()
    return "", 204


@app.route("/jobs/<job_id>/photos/<name>")
def review_photo(job_id, name):
    """
    Sends a small version of a photo the user is asked to check.

    Parameters:
    job_id (str): The job id.
    name (str): One of the names in the job's matches.

    Returns:
    Response: A JPEG, or 404 for anything that isn't up for review.
    """
    job = store.get(job_id)
    if job is None or not job.matches or name not in job.matches["match"] + job.matches["unsure"]:
        abort(404)
    try:
        small = faces.thumbnail(os.path.join(store.folder(job_id), "photos", name))
    except faces.FaceError:
        abort(404)
    response = send_file(small, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "private, max-age=3600"
    return response


@app.route("/jobs/<job_id>/select", methods=["POST"])
def select_photos(job_id):
    """
    Zips the photos picked from a person search.

    The JSON body is {"photos": [names]}, or {"all": true} for the whole album.

    Parameters:
    job_id (str): The job id.

    Returns:
    Response: 204, 400 when nothing valid is picked, or 409 when the job isn't up for review.
    """
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    job = store.get(job_id)
    if job is None or not job.matches:
        return jsonify({"error": "These photos can't be picked any more"}), 409
    only = None
    if body.get("all") is not True:
        picked = body.get("photos")
        offered = set(job.matches["match"] + job.matches["unsure"])
        only = {name for name in picked if isinstance(name, str)} if isinstance(picked, list) else set()
        if not only or not only <= offered:
            return jsonify({"error": "Pick at least one photo"}), 400
    if not store.claim_review(job_id):
        return jsonify({"error": "These photos can't be picked any more"}), 409
    threading.Thread(target=zip_photos, args=(job_id, job.note, only)).start()
    return "", 204


@app.route("/info", methods=["POST"])
def video_info():
    """
    Returns a video's preview details, resolutions and subtitle languages.

    Returns:
    Response: JSON with title, thumbnail, uploader, duration, resolutions and
    subtitles, or {"error": ...}.
    """
    url = request.form.get("url")

    try:
        info = get_video_info(url)

        # A list of videos can't be previewed as one; batch mode handles it
        if info.get("_type") == "playlist" or "entries" in info:
            count = len(list(info.get("entries") or []))
            return jsonify({"error": f'This link is a playlist of {count} videos. '
                                     f'Tap "Paste several links or a playlist" to download them'})

        return jsonify({
            "title": info.get("title"),
            "thumbnail": info.get("thumbnail"),
            "uploader": info.get("uploader"),
            "site": site_name(info),
            "duration": info.get("duration"),
            # Lets the page show the thumbnail at the video's real shape
            "width": info.get("width"),
            "height": info.get("height"),
            "resolutions": get_resolutions_with_sizes(info),
            "subtitles": get_subtitle_languages(info),
        })

    except Exception as e:
        return jsonify({"error": friendly_error(e, fallback="Video not found or invalid URL")})


# Port 5050 because macOS AirPlay takes 5000
PORT = 5050


def start_tunnel():
    """
    Starts a temporary Cloudflare Tunnel that gives the app a public URL.

    Needs `brew install cloudflared`; it prints a random *.trycloudflare.com address.

    Returns:
    subprocess.Popen/None: The cloudflared process, or None if it isn't installed.
    """
    try:
        return subprocess.Popen(["cloudflared", "tunnel", "--url", f"http://localhost:{PORT}"])
    except FileNotFoundError:
        print("cloudflared not found - running without a public link")
        return None


def stop_tunnel(tunnel):
    """
    Stops the cloudflared process, forcing it if it doesn't exit in 5 seconds.

    Parameters:
    tunnel (subprocess.Popen/None): The process from start_tunnel().
    """
    if tunnel is None:
        return
    tunnel.terminate()
    try:
        tunnel.wait(timeout=5)
    except subprocess.TimeoutExpired:
        tunnel.kill()


def prepare_store():
    """
    Loads jobs from the last run and starts the 24-hour cleanup.

    Every way of starting the server (app.py, desktop_app.py) must call this,
    or old downloads are never deleted.
    """
    store.load()
    store.start_cleanup_thread()


def main(argv=None):
    """
    Runs the web app; with --tunnel, also one public tunnel that closes when the app stops.

    Debug mode stays off: its auto-reloader re-ran this function on every code
    change, leaving a new cloudflared behind each time, and its debugger must
    never be reachable through the public link.

    Parameters:
    argv (list/None): Command-line arguments; defaults to sys.argv[1:].
    """
    parser = argparse.ArgumentParser(description="Video Downloader web app")
    parser.add_argument("--tunnel", action="store_true",
                        help="also open a public *.trycloudflare.com link (needs cloudflared)")
    args = parser.parse_args(argv)

    prepare_store()

    # `kill` (SIGTERM) normally skips finally blocks; turn it into a normal exit
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(0))

    phone_link = phone_link_for_this_mac()
    if phone_link:
        print(f"On your phone (same Wi-Fi), open once: {phone_link}")
    tunnel = start_tunnel() if args.tunnel else None
    if tunnel:
        print(f"For the public link, add ?code={ACCESS_CODE} to its address the first time")
    try:
        # 0.0.0.0 allows other devices on the LAN
        app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)
    finally:
        stop_tunnel(tunnel)


if __name__ == "__main__":
    main()
