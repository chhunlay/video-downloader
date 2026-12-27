"""Tests for the Flask routes in app.py, with downloads faked out."""

import json
import logging
import os
import threading
import time

import pytest
import yt_dlp

import access
import app as webapp
from jobs import JobStore

# Captured before the store fixture (conftest.py) swaps threading.Thread for InlineThread
RealThread = threading.Thread

# A visitor on another device; downloads from this Mac go to ~/Downloads instead
REMOTE_VISITOR = "203.0.113.9"


@pytest.fixture
def client(store):
    """
    Gives a Flask test client backed by the temp job store.

    Parameters:
    store (JobStore): The temp store fixture.

    Returns:
    flask.testing.FlaskClient: The test client.
    """
    webapp.app.config["TESTING"] = True
    test_client = webapp.app.test_client()
    # Requests from REMOTE_VISITOR act as an unlocked phone; test_access.py covers locking
    test_client.set_cookie(access.COOKIE, access.cookie_value(webapp.ACCESS_CODE))
    return test_client


def fake_download(calls=None, extra_files=(), error=None):
    """
    Builds a stand-in for download_media that writes clip.mp4 into out_dir.

    Parameters:
    calls (list/None): Receives the kwargs of each call.
    extra_files (tuple): More file names to create next to the clip.
    error (Exception/None): Raised instead of downloading.

    Returns:
    callable: The fake.
    """
    def fake(url, dtype, out_dir, **kwargs):
        if calls is not None:
            calls.append({"url": url, "dtype": dtype, **kwargs})
        if error:
            raise error
        for name in ("clip.mp4", *extra_files):
            with open(os.path.join(out_dir, name), "wb") as f:
                f.write(b"bytes-" + name.encode())
        return os.path.join(out_dir, "clip.mp4")
    return fake


def start(client, **form):
    """
    Posts a single download and returns the response.

    Parameters:
    client (flask.testing.FlaskClient): The test client.
    **form: Form fields; url and type default to a video link.

    Returns:
    flask.Response: The /download response.
    """
    data = {"url": "https://x", "type": "video", **form}
    return client.post("/download", data=data, environ_base={"REMOTE_ADDR": REMOTE_VISITOR})


def test_index_page(client):
    """Checks the main page renders."""
    response = client.get("/")
    assert response.status_code == 200
    assert b"Video Downloader" in response.data


def test_info_returns_preview(client, monkeypatch):
    """Checks /info returns the preview fields, resolutions and subtitle languages."""
    fake_info = {
        "title": "Clip", "thumbnail": "t.jpg", "uploader": "Me", "duration": 10,
        "width": 1280, "height": 720,
        "formats": [{"height": 720, "vcodec": "avc1", "filesize": 1024 * 1024}],
        "subtitles": {"km": [{"name": "Khmer"}]},
    }
    monkeypatch.setattr(webapp, "get_video_info", lambda url: fake_info)
    data = client.post("/info", data={"url": "https://x"}).get_json()
    assert data["title"] == "Clip"
    assert (data["width"], data["height"]) == (1280, 720)
    assert data["resolutions"] == [[720, "1.0MB"]]
    assert data["subtitles"] == [{"code": "km", "name": "Khmer", "auto": False, "translated": False}]


def test_info_turns_playlists_away(client, monkeypatch):
    """Checks a playlist-only link points to batch mode instead of previewing one video."""
    playlist = {"_type": "playlist", "title": "Ads", "entries": [{"url": "a"}, {"url": "b"}, {"url": "c"}]}
    monkeypatch.setattr(webapp, "get_video_info", lambda url: playlist)
    error = client.post("/info", data={"url": "https://x"}).get_json()["error"]
    assert "3 videos" in error and "Paste several links or a playlist" in error


def test_info_names_the_site(client, monkeypatch):
    """Checks /info says which site the link is from."""
    monkeypatch.setattr(webapp, "get_video_info", lambda url: {"title": "Clip", "extractor_key": "Vimeo"})
    assert client.post("/info", data={"url": "https://x"}).get_json()["site"] == "Vimeo"


def test_info_reports_errors(client, monkeypatch):
    """Checks /info turns an exception into an error message."""
    def boom(url):
        raise RuntimeError("Video unavailable")
    monkeypatch.setattr(webapp, "get_video_info", boom)
    assert client.post("/info", data={"url": "bad"}).get_json() == {"error": "This video is unavailable"}


def test_info_hides_unknown_errors_behind_a_plain_message(client, monkeypatch):
    """Checks an unrecognised yt-dlp error isn't shown raw on the page."""
    def boom(url):
        raise RuntimeError("ERROR: [generic] x: some internal extractor failure (caused by KeyError('a'))")
    monkeypatch.setattr(webapp, "get_video_info", boom)
    assert client.post("/info", data={"url": "x"}).get_json() == {"error": "Video not found or invalid URL"}


@pytest.mark.parametrize("message, expected", [
    ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", "This video is private"),
    ("ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate", "This video is age-restricted"),
    ("ERROR: Unsupported URL: https://example.com/x", "This site isn't supported"),
    ("ERROR: [youtube] abc: Video unavailable", "This video is unavailable"),
    ("ERROR: [generic] x: Unable to download webpage: Failed to resolve 'x'", "Couldn't reach the site. Check the link or try again"),
    ("ERROR: unable to download video data: HTTP Error 403: Forbidden", "The site refused the download. Try again in a moment"),
    ("ERROR: [youtube] abc: Requested format is not available", "That quality isn't available for this video"),
    ("ERROR: [vimeo] 1: The web client only works when logged-in. Use --cookies", webapp.LOGIN_NEEDED),
    ("ERROR: [Reddit] 6rr: Account authentication is required. Use --cookies-from-browser", webapp.LOGIN_NEEDED),
    ("ERROR: [twitter] 64: No video could be found in this tweet", "This post has no video"),
    ("No subtitles found for that language", "No subtitles found for that language"),
])
def test_friendly_error(message, expected):
    """
    Checks common yt-dlp errors become plain sentences, and others are kept (cleaned).

    Parameters:
    message (str): The raw error text.
    expected (str): What the page should show.
    """
    assert webapp.friendly_error(Exception(message)) == expected


def test_download_single_success(client, store, monkeypatch):
    """Checks a single download becomes a finished job with its file."""
    monkeypatch.setattr(webapp, "download_media", fake_download())
    job_id = start(client).get_json()["job_id"]
    job = store.get(job_id)
    assert job.status == "done"
    assert job.files == ["clip.mp4"]
    assert job.title == "clip"


def test_download_counts_in_stats(client, monkeypatch):
    """Checks a finished download is counted on /stats with its site and type."""
    monkeypatch.setattr(webapp, "download_media", fake_download())
    start(client, url="https://www.youtube.com/watch?v=abc", type="audio")
    assert client.get("/stats").get_json() == {
        "total": 1, "this_week": 1, "video_percent": 0, "audio_percent": 100, "photos_percent": 0, "top_site": "YouTube",
        "total_bytes": len(b"bytes-clip.mp4"),
    }


def test_failed_download_not_counted(client, monkeypatch):
    """Checks a failed download is not counted on /stats."""
    error = yt_dlp.utils.DownloadError("ERROR: [youtube] abc123: Video unavailable")
    monkeypatch.setattr(webapp, "download_media", fake_download(error=error))
    start(client)
    assert client.get("/stats").get_json()["total"] == 0


def test_stats_error_keeps_download(client, store, monkeypatch):
    """Checks a stats file that can't be written doesn't fail the download."""
    monkeypatch.setattr(webapp, "download_media", fake_download())
    monkeypatch.setattr(webapp, "STATS_FILE", os.devnull + "/stats.jsonl")
    job_id = start(client).get_json()["job_id"]
    assert store.get(job_id).status == "done"


def test_download_passes_options(client, monkeypatch):
    """Checks form options reach download_media in the right shape."""
    calls = []
    monkeypatch.setattr(webapp, "download_media", fake_download(calls))
    start(client, audio_quality="320", trim_start="0:30", trim_end="1:15",
          sub_lang="km", sub_mode="srt", resolution="720")
    kwargs = calls[0]
    assert kwargs["trim"] == (30, 75)
    assert kwargs["audio_quality"] == "320"
    assert kwargs["subtitles"] == {"lang": "km", "mode": "srt"}
    assert kwargs["resolution"] == "720"


def test_download_defaults(client, monkeypatch):
    """Checks a bare form downloads everything at 192 kbps with no subtitles."""
    calls = []
    monkeypatch.setattr(webapp, "download_media", fake_download(calls))
    start(client, type="audio")
    kwargs = calls[0]
    assert kwargs["trim"] is None
    assert kwargs["audio_quality"] == "192"
    assert kwargs["subtitles"] is None


def test_download_includes_srt_file(client, store, monkeypatch):
    """Checks a saved .srt is listed after the video."""
    monkeypatch.setattr(webapp, "download_media", fake_download(extra_files=("clip.km.srt",)))
    job_id = start(client, sub_lang="km", sub_mode="srt").get_json()["job_id"]
    assert store.get(job_id).files == ["clip.mp4", "clip.km.srt"]


@pytest.mark.parametrize("form", [
    {"trim_start": "abc"},
    {"trim_start": "2:00", "trim_end": "1:00"},
    {"audio_quality": "999"},
    {"sub_lang": "km", "sub_mode": "xyz"},
    {"sub_mode": "srt"},
    {"type": "gif"},
    {"url": ""},
    {"resolution": "big"},
])
def test_download_rejects_bad_input(client, tmp_path, form):
    """
    Checks invalid forms get a 400 with a message and create no job.

    Parameters:
    client (flask.testing.FlaskClient): The test client.
    tmp_path (pathlib.Path): The store's folder.
    form (dict): The bad fields.
    """
    response = start(client, **form)
    assert response.status_code == 400
    assert response.get_json()["error"]
    assert os.listdir(tmp_path) == []


def test_download_failure_sets_error(client, store, monkeypatch):
    """Checks a failed download stores a short, readable error."""
    error = yt_dlp.utils.DownloadError("ERROR: [youtube] abc123: Video unavailable")
    monkeypatch.setattr(webapp, "download_media", fake_download(error=error))
    job_id = start(client).get_json()["job_id"]
    job = store.get(job_id)
    assert job.status == "error"
    assert job.error == "This video is unavailable"


def lookup(client, *ids):
    """
    Asks for jobs the way the page follows its downloads.

    Parameters:
    client (flask.testing.FlaskClient): The test client.
    *ids (str): Job ids.

    Returns:
    dict: Each id's public fields, or None.
    """
    return client.post("/jobs/lookup", json={"ids": list(ids)}).get_json()["jobs"]


def test_lookup_shows_finished_files_but_not_options(client, store):
    """Checks a finished job reports its files and keeps its options private."""
    job = store.create("single", "video", {})
    store.update(job.id, status="done", percent=100, files=["clip.mp4"])
    found = lookup(client, job.id)[job.id]
    assert found["files"] == ["clip.mp4"]
    assert "options" not in found


def test_two_jobs_progress_independent(client, store):
    """Checks one lookup reports several downloads, each with its own state."""
    a = store.create("single", "video", {})
    b = store.create("single", "video", {})
    store.update(a.id, status="error", percent=40, error="nope")
    store.update(b.id, status="downloading", percent=70)
    found = lookup(client, a.id, b.id)
    assert (found[a.id]["status"], found[a.id]["percent"]) == ("error", 40)
    assert (found[b.id]["status"], found[b.id]["percent"]) == ("downloading", 70)


def test_cancelled_job_is_gone_from_lookup(client, store):
    """Checks a download cancelled in one tab reads as gone in another."""
    job = store.create("single", "video", {})
    assert client.delete(f"/jobs/{job.id}").status_code == 204
    assert lookup(client, job.id) == {job.id: None}


@pytest.mark.parametrize("line, kept", [
    ('127.0.0.1 - - "POST /jobs/lookup HTTP/1.1" 200 -', False),
    ('127.0.0.1 - - "POST /jobs/lookup HTTP/1.1" 401 -', True),
    ('127.0.0.1 - - "POST /download HTTP/1.1" 200 -', True),
])
def test_progress_checks_stay_out_of_the_log(line, kept):
    """Checks only successful progress checks are left out of the request log."""
    record = logging.LogRecord("werkzeug", logging.INFO, "", 0, "%s", (line,), None)
    assert webapp.not_a_poll(record) is kept


def test_files_are_scoped_to_job(client, store, tmp_path):
    """Checks two jobs with the same file name each serve their own file, and keep it."""
    jobs = [store.create("single", "video", {}) for _ in range(2)]
    for n, job in enumerate(jobs):
        (tmp_path / job.id / "clip.mp4").write_bytes(f"video-{n}".encode())
    for n, job in enumerate(jobs):
        response = client.get(f"/files/{job.id}/clip.mp4")
        assert response.data == f"video-{n}".encode()
        assert "attachment" in response.headers["Content-Disposition"]
        response.close()
        assert (tmp_path / job.id / "clip.mp4").exists()


def test_files_blocks_traversal_and_job_json(client, store, tmp_path):
    """Checks /files can't escape the job folder or expose job.json."""
    a = store.create("single", "video", {})
    b = store.create("single", "video", {})
    (tmp_path / b.id / "clip.mp4").write_bytes(b"secret")
    assert client.get(f"/files/{a.id}/..%2F{b.id}%2Fclip.mp4").status_code == 404
    assert client.get(f"/files/{a.id}/job.json").status_code == 404
    assert client.get(f"/files/{'f' * 32}/clip.mp4").status_code == 404


def test_jobs_lookup(client, store):
    """Checks lookup returns known jobs and null for unknown or malformed ids."""
    job = store.create("single", "audio", {})
    unknown = "e" * 32
    data = client.post("/jobs/lookup", json={"ids": [job.id, unknown, "../x"]}).get_json()
    assert data["jobs"][job.id]["dtype"] == "audio"
    assert data["jobs"][unknown] is None
    assert data["jobs"]["../x"] is None


def test_jobs_lookup_rejects_bad_requests(client):
    """Checks lookup refuses a missing list or more than 100 ids."""
    assert client.post("/jobs/lookup", json={}).status_code == 400
    assert client.post("/jobs/lookup", json={"ids": ["a" * 32] * 101}).status_code == 400


def test_delete_job(client, store, tmp_path):
    """Checks deleting a job removes it, and a second delete is a 404."""
    job = store.create("single", "video", {})
    assert client.delete(f"/jobs/{job.id}").status_code == 204
    assert not (tmp_path / job.id).exists()
    assert client.delete(f"/jobs/{job.id}").status_code == 404


def job_state(store, job):
    """
    Reads a job's progress fields.

    Parameters:
    store (JobStore): The store.
    job (Job): The job.

    Returns:
    tuple: (status, percent).
    """
    current = store.get(job.id)
    return current.status, current.percent


def test_job_hook_states(store):
    """Checks download, processing and re-encode map to one bar: 0-90% downloading, then up to 100%."""
    job = store.create("single", "video", {})
    hook = webapp.make_job_hook(job.id)
    hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 4})
    assert job_state(store, job) == ("downloading", 22)
    hook({"status": "finished"})
    assert job_state(store, job) == ("processing", 90)
    hook({"status": "normalizing", "percent": 60})
    assert job_state(store, job) == ("optimizing", 96)


def test_job_hook_video_and_audio_never_go_back(store):
    """Checks a video + audio download fills one bar by bytes instead of restarting for the audio."""
    job = store.create("single", "video", {})
    hook = webapp.make_job_hook(job.id)
    hook({"status": "plan", "part_sizes": [300, 100]})

    hook({"status": "downloading", "downloaded_bytes": 300, "total_bytes": 300})
    assert job_state(store, job) == ("downloading", 67)
    hook({"status": "finished", "downloaded_bytes": 300, "total_bytes": 300})
    assert job_state(store, job) == ("downloading", 67)
    hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
    assert job_state(store, job) == ("downloading", 78)
    hook({"status": "finished", "downloaded_bytes": 100, "total_bytes": 100})
    assert job_state(store, job) == ("processing", 90)


def test_job_hook_unknown_sizes_split_the_bar_evenly(store):
    """Checks parts of unknown size each get an equal share of the bar."""
    job = store.create("single", "video", {})
    hook = webapp.make_job_hook(job.id)
    hook({"status": "plan", "part_sizes": [None, 100]})
    hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2})
    assert job_state(store, job) == ("downloading", 22)
    hook({"status": "finished"})
    hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2})
    assert job_state(store, job) == ("downloading", 67)


def test_job_hook_percent_never_drops(store):
    """Checks a shrinking estimate can't move the bar backwards."""
    job = store.create("single", "video", {})
    hook = webapp.make_job_hook(job.id)
    hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes_estimate": 100})
    hook({"status": "downloading", "downloaded_bytes": 60, "total_bytes_estimate": 200})
    assert job_state(store, job) == ("downloading", 45)


def test_job_hook_reports_bytes_speed_and_time_left(store):
    """Checks the job carries the whole download's bytes, the speed and the time left."""
    job = store.create("single", "video", {})
    hook = webapp.make_job_hook(job.id)
    hook({"status": "plan", "part_sizes": [3000, 1000]})
    hook({"status": "finished", "downloaded_bytes": 3000, "total_bytes": 3000})
    hook({"status": "downloading", "downloaded_bytes": 500, "total_bytes": 1000, "speed": 100.0})
    current = store.get(job.id)
    assert (current.downloaded_bytes, current.total_bytes) == (3500, 4000)
    assert (current.speed, current.eta) == (100, 5)


def test_job_hook_unknown_total_leaves_size_and_time_out(store):
    """Checks a download of unknown size still reports bytes and speed, but no total or time left."""
    job = store.create("single", "video", {})
    hook = webapp.make_job_hook(job.id)
    hook({"status": "downloading", "downloaded_bytes": 1234, "speed": 50.0})
    current = store.get(job.id)
    assert (current.downloaded_bytes, current.total_bytes, current.speed, current.eta) == (1234, None, 50, None)
    assert current.percent == 0


def test_job_hook_ignores_downloading_after_the_last_part(store):
    """Checks a late download report after every part finished can't pull the bar back."""
    job = store.create("single", "audio", {})
    hook = webapp.make_job_hook(job.id)
    hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 4})
    hook({"status": "finished"})
    hook({"status": "downloading", "downloaded_bytes": 3, "total_bytes": 4})
    assert job_state(store, job) == ("processing", 90)


def test_job_hook_ignores_subtitle_downloads(store):
    """Checks the subtitle file, fetched before the video, doesn't move the bar or end the download."""
    job = store.create("single", "video", {})
    hook = webapp.make_job_hook(job.id)
    subtitle = {"ext": "vtt", "url": "https://x/sub.vtt"}
    hook({"status": "downloading", "downloaded_bytes": 9, "total_bytes": 10, "info_dict": subtitle})
    hook({"status": "finished", "info_dict": subtitle})
    assert job_state(store, job) == ("queued", 0)
    hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 4, "info_dict": {"format_id": "18"}})
    assert job_state(store, job) == ("downloading", 22)


def test_job_hook_clears_details_after_downloading(store):
    """Checks bytes, speed and time left are cleared once the download moves on to processing."""
    job = store.create("single", "video", {})
    hook = webapp.make_job_hook(job.id)
    hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 4, "speed": 9.0})
    hook({"status": "finished"})
    current = store.get(job.id)
    assert (current.downloaded_bytes, current.total_bytes, current.speed, current.eta) == (None,) * 4


def test_job_hook_saves_details_at_most_twice_a_second(store, monkeypatch):
    """Checks byte-only changes are saved every 0.5 s, not on every yt-dlp update."""
    job = store.create("single", "video", {})
    now = [100.0]
    monkeypatch.setattr(webapp.time, "monotonic", lambda: now[0])
    hook = webapp.make_job_hook(job.id)
    hook({"status": "downloading", "downloaded_bytes": 1000, "total_bytes": 10**9})
    hook({"status": "downloading", "downloaded_bytes": 2000, "total_bytes": 10**9})
    assert store.get(job.id).downloaded_bytes == 1000
    now[0] += 0.5
    hook({"status": "downloading", "downloaded_bytes": 3000, "total_bytes": 10**9})
    assert store.get(job.id).downloaded_bytes == 3000


@pytest.mark.parametrize("message, expected", [
    ("ERROR: [youtube] abc123: Video unavailable", "Video unavailable"),
    ("ERROR: Unsupported URL: https://x", "Unsupported URL: https://x"),
    ("No subtitles found for that language", "No subtitles found for that language"),
])
def test_clean_error(message, expected):
    """
    Checks yt-dlp's prefixes are stripped from error messages.

    Parameters:
    message (str): The raw error text.
    expected (str): The cleaned text.
    """
    assert webapp.clean_error(Exception(message)) == expected


# ---------- Batch ----------

def fake_batch_download(fail_urls=(), progress=None):
    """
    Builds a stand-in for download_media that saves every link as same-named "Video.mp4".

    Parameters:
    fail_urls (tuple): Links that raise instead of downloading.
    progress (dict/None): {url: callable(progress_hook)} run during that link's download.

    Returns:
    callable: The fake.
    """
    def fake(url, dtype, out_dir, progress_hook=None, **kwargs):
        if progress and url in progress:
            progress[url](progress_hook)
        if url in fail_urls:
            raise yt_dlp.utils.DownloadError(f"ERROR: [generic] {url[-1]}: Video unavailable")
        path = os.path.join(out_dir, "Video.mp4")
        with open(path, "w") as f:
            f.write(url)
        return path
    return fake


def start_batch(client, links):
    """
    Posts a batch download.

    Parameters:
    client (flask.testing.FlaskClient): The test client.
    links (list): The links, sent one per line.

    Returns:
    flask.Response: The /download response.
    """
    return client.post("/download", data={"mode": "batch", "type": "video", "urls": "\n".join(links)},
                       environ_base={"REMOTE_ADDR": REMOTE_VISITOR})


def zip_contents(store, job):
    """
    Reads a finished batch job's zip.

    Parameters:
    store (JobStore): The store.
    job (Job): The batch job.

    Returns:
    dict: {name in zip: file text}.
    """
    import zipfile
    with zipfile.ZipFile(os.path.join(store.folder(job.id), job.files[0])) as z:
        return {name: z.read(name).decode() for name in z.namelist()}


def test_batch_zips_all_items(client, store, monkeypatch):
    """Checks every link ends up in one zip, numbered in order, with no loose files left."""
    monkeypatch.setattr(webapp, "download_media", fake_batch_download())
    job_id = start_batch(client, ["https://a", "https://b", "https://c"]).get_json()["job_id"]
    job = store.get(job_id)
    assert job.status == "done"
    assert job.files == [f"batch-{job_id[:8]}.zip"]
    assert job.item_count == 3
    assert job.title == "Batch (3 items)"
    assert zip_contents(store, job) == {
        "01 - Video.mp4": "https://a", "02 - Video.mp4": "https://b", "03 - Video.mp4": "https://c",
    }
    assert sorted(os.listdir(store.folder(job_id))) == [f"batch-{job_id[:8]}.zip", "job.json"]


def test_batch_partial_failure(client, store, monkeypatch):
    """Checks a broken link is skipped and reported while the rest are zipped."""
    monkeypatch.setattr(webapp, "download_media", fake_batch_download(fail_urls=("https://b",)))
    job_id = start_batch(client, ["https://a", "https://b", "https://c"]).get_json()["job_id"]
    job = store.get(job_id)
    assert job.status == "done"
    assert sorted(zip_contents(store, job)) == ["01 - Video.mp4", "03 - Video.mp4"]
    assert job.failed_items == [{"url": "https://b", "error": "This video is unavailable"}]


def test_batch_counts_each_item(client, monkeypatch):
    """Checks a batch counts each downloaded link, not the failed ones."""
    monkeypatch.setattr(webapp, "download_media", fake_batch_download(fail_urls=("https://b",)))
    start_batch(client, ["https://a", "https://b", "https://c"])
    assert client.get("/stats").get_json()["total"] == 2


def test_batch_all_fail(client, store, monkeypatch):
    """Checks a batch where nothing downloaded ends as an error."""
    monkeypatch.setattr(webapp, "download_media",
                        fake_batch_download(fail_urls=("https://a", "https://b")))
    job_id = start_batch(client, ["https://a", "https://b"]).get_json()["job_id"]
    job = store.get(job_id)
    assert job.status == "error"
    assert job.files == []


def test_batch_too_many_links(client, tmp_path):
    """Checks more than 50 links is refused before any job is made."""
    response = start_batch(client, [f"https://v{i}" for i in range(51)])
    assert response.status_code == 400
    assert "max 50" in response.get_json()["error"]
    assert os.listdir(tmp_path) == []


def test_batch_ignores_trim_and_subtitles(client, monkeypatch):
    """Checks batch mode never trims or adds subtitles, but keeps quality settings."""
    calls = []

    def fake(url, dtype, out_dir, **kwargs):
        calls.append(kwargs)
        return fake_batch_download()(url, dtype, out_dir)

    monkeypatch.setattr(webapp, "download_media", fake)
    client.post("/download", data={
        "mode": "batch", "type": "audio", "urls": "https://a", "audio_quality": "320",
        "trim_start": "0:10", "sub_lang": "km", "sub_mode": "burn",
    })
    assert calls[0]["trim"] is None
    assert calls[0]["subtitles"] is None
    assert calls[0]["audio_quality"] == "320"


def test_batch_progress_overall(client, store, monkeypatch):
    """Checks progress is reported across the whole batch, not per item."""
    seen = {}

    def halfway(hook):
        hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2})
        job = next(iter(store._jobs.values()))
        seen.update(percent=job.percent, item_index=job.item_index)

    monkeypatch.setattr(webapp, "download_media",
                        fake_batch_download(progress={"https://b": halfway}))
    start_batch(client, ["https://a", "https://b", "https://c", "https://d"])
    assert seen == {"percent": 36, "item_index": 1}


# ---------- Review fixes ----------

@pytest.mark.parametrize("lang", [".*", "../x", "all", "en/../../a", "-en"])
def test_download_rejects_bad_subtitle_language(client, tmp_path, lang):
    """
    Checks subtitle languages must look like language codes.

    Parameters:
    client (flask.testing.FlaskClient): The test client.
    tmp_path (pathlib.Path): The store's folder.
    lang (str): The bad code.
    """
    response = start(client, sub_lang=lang, sub_mode="srt")
    assert response.status_code == 400
    assert os.listdir(tmp_path) == []


@pytest.mark.parametrize("lang", ["en", "en-US", "zh-Hans", "km-orig"])
def test_download_accepts_real_subtitle_languages(client, monkeypatch, lang):
    """
    Checks real language codes are accepted.

    Parameters:
    client (flask.testing.FlaskClient): The test client.
    monkeypatch (pytest.MonkeyPatch): pytest's patcher.
    lang (str): The code.
    """
    monkeypatch.setattr(webapp, "download_media", fake_download())
    assert start(client, sub_lang=lang, sub_mode="srt").status_code == 200


def test_batch_bad_playlist_is_400(client, tmp_path, monkeypatch):
    """Checks a broken playlist link gives a readable 400, not a server error."""
    def broken(url):
        raise yt_dlp.utils.DownloadError("ERROR: playlist does not exist")
    monkeypatch.setattr(webapp_downloader(), "_extract_playlist", broken)
    response = start_batch(client, ["https://a.com/v1", "https://youtube.com/playlist?list=X"])
    assert response.status_code == 400
    assert "Couldn't read playlist" in response.get_json()["error"]


def webapp_downloader():
    """
    Gets the downloader module the app uses.

    Returns:
    module: downloader.
    """
    import downloader
    return downloader


def test_lookup_rejects_non_object_body(client):
    """Checks a JSON list body is a 400, not a server error."""
    assert client.post("/jobs/lookup", json=[1, 2]).status_code == 400


def test_delete_during_download_stops_and_cleans_up(client, store, tmp_path, monkeypatch):
    """Checks deleting a running job stops the download and leaves no folder behind."""
    def fake(url, dtype, out_dir, progress_hook=None, **kwargs):
        job_id = os.path.basename(out_dir)
        client.delete(f"/jobs/{job_id}")
        progress_hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 2})
        os.makedirs(out_dir, exist_ok=True)  # yt-dlp would recreate the folder
        raise AssertionError("download should have been cancelled")

    monkeypatch.setattr(webapp, "download_media", fake)
    start(client)
    assert os.listdir(tmp_path) == []


def test_delete_during_batch_skips_remaining_items(client, store, tmp_path, monkeypatch):
    """Checks a deleted batch stops before the next item and removes its folder."""
    calls = []

    def fake(url, dtype, out_dir, progress_hook=None, **kwargs):
        calls.append(url)
        job_id = os.path.basename(os.path.dirname(out_dir))
        client.delete(f"/jobs/{job_id}")
        return fake_batch_download()(url, dtype, out_dir)

    monkeypatch.setattr(webapp, "download_media", fake)
    start_batch(client, ["https://a", "https://b", "https://c"])
    assert calls == ["https://a"]
    assert os.listdir(tmp_path) == []


def test_worker_for_missing_job_does_nothing(store):
    """Checks a worker whose job was deleted before it started just returns."""
    webapp.run_single("a" * 32, "https://x")
    webapp.run_batch("b" * 32, ["https://x"])


def test_jobs_run_at_most_two_at_a_time(store, monkeypatch):
    """Checks extra downloads wait their turn instead of all running at once."""
    monkeypatch.setattr(webapp.threading, "Thread", RealThread)
    monkeypatch.setattr(webapp, "JOB_SLOTS", threading.BoundedSemaphore(2))
    running, peak, lock = [0], [0], threading.Lock()

    def fake(url, dtype, out_dir, **kwargs):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.2)
        with lock:
            running[0] -= 1
        return fake_download()(url, dtype, out_dir)

    monkeypatch.setattr(webapp, "download_media", fake)
    webapp.app.config["TESTING"] = True
    client = webapp.app.test_client()
    client.set_cookie(access.COOKIE, access.cookie_value(webapp.ACCESS_CODE))
    ids = [start(client).get_json()["job_id"] for _ in range(4)]
    deadline = time.time() + 5
    while time.time() < deadline and not all(store.get(i).status == "done" for i in ids):
        time.sleep(0.05)
    assert all(store.get(i).status == "done" for i in ids)
    assert peak[0] == 2


def test_download_refused_when_disk_is_low(client, tmp_path, monkeypatch):
    """Checks new downloads are refused while free disk space is low."""
    monkeypatch.setattr(webapp, "download_media", fake_download())
    usage = type("U", (), {"free": 100 * 1024 * 1024})()
    monkeypatch.setattr(webapp.shutil, "disk_usage", lambda path: usage)
    response = start(client)
    assert response.status_code == 503
    assert os.listdir(tmp_path) == []


# ---------- Startup and tunnel ----------

class FakeTunnel:
    """Stands in for the cloudflared process."""

    def __init__(self, args, **kwargs):
        """
        Records the command.

        Parameters:
        args (list): The command line.
        **kwargs: Ignored Popen options.
        """
        self.args = args
        self.terminated = False

    def terminate(self):
        """Marks the tunnel as stopped."""
        self.terminated = True

    def wait(self, timeout=None):
        """
        Pretends the process exited.

        Parameters:
        timeout (float/None): Ignored.

        Returns:
        int: 0.
        """
        return 0


@pytest.fixture
def fake_startup(monkeypatch, store):
    """
    Fakes cloudflared, the web server and signal setup so main() can run in a test.

    Parameters:
    monkeypatch (pytest.MonkeyPatch): pytest's patcher.
    store (JobStore): The temp store fixture.

    Returns:
    dict: "tunnels" (FakeTunnel list), "run" (app.run kwargs) and "signals" (handlers set).
    """
    seen = {"tunnels": [], "run": {}, "signals": {}}

    def fake_popen(args, **kwargs):
        tunnel = FakeTunnel(args, **kwargs)
        seen["tunnels"].append(tunnel)
        return tunnel

    monkeypatch.setattr(webapp.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(webapp.app, "run", lambda **kwargs: seen["run"].update(kwargs))
    monkeypatch.setattr(webapp.signal, "signal",
                        lambda signum, handler: seen["signals"].__setitem__(signum, handler))
    monkeypatch.setattr(store, "start_cleanup_thread", lambda: None)
    return seen


def test_main_runs_without_debug_or_reloader(fake_startup):
    """Checks the server runs with no debugger and no auto-reloader, which spawned extra tunnels."""
    webapp.main([])
    assert fake_startup["run"]["debug"] is False
    assert fake_startup["run"]["use_reloader"] is False
    assert fake_startup["run"]["port"] == 5050


def test_main_starts_no_tunnel_by_default(fake_startup):
    """Checks the public link only opens when asked for."""
    webapp.main([])
    assert fake_startup["tunnels"] == []
    assert fake_startup["run"]["port"] == 5050


def test_main_starts_one_tunnel_and_stops_it(fake_startup):
    """Checks --tunnel starts exactly one tunnel and it is closed when the server stops."""
    webapp.main(["--tunnel"])
    assert len(fake_startup["tunnels"]) == 1
    assert fake_startup["tunnels"][0].args == ["cloudflared", "tunnel", "--url", "http://localhost:5050"]
    assert fake_startup["tunnels"][0].terminated


def test_main_stops_tunnel_on_ctrl_c(fake_startup, monkeypatch):
    """Checks Ctrl+C still closes the tunnel."""
    def interrupted(**kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(webapp.app, "run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        webapp.main(["--tunnel"])
    assert fake_startup["tunnels"][0].terminated


def test_sigterm_exits_cleanly(fake_startup):
    """Checks `kill` turns into a normal exit, so the tunnel cleanup runs."""
    webapp.main(["--tunnel"])
    handler = fake_startup["signals"][webapp.signal.SIGTERM]
    with pytest.raises(SystemExit):
        handler(webapp.signal.SIGTERM, None)


def test_main_without_cloudflared_still_serves(fake_startup, monkeypatch):
    """Checks a missing cloudflared only skips the public link."""
    def missing(args, **kwargs):
        raise FileNotFoundError("cloudflared")
    monkeypatch.setattr(webapp.subprocess, "Popen", missing)
    webapp.main(["--tunnel"])
    assert fake_startup["run"]["port"] == 5050


# ---------- Browser downloads and the working folder ----------

def start_local(client, **form):
    """
    Posts a single download from this Mac (localhost, not through the tunnel).

    Parameters:
    client (flask.testing.FlaskClient): The test client.
    **form: Extra form fields.

    Returns:
    flask.Response: The /download response.
    """
    data = {"url": "https://x", "type": "video", **form}
    return client.post("/download", data=data, environ_base={"REMOTE_ADDR": "127.0.0.1"})


def test_local_download_is_fetched_by_the_browser(client, store, tmp_path, monkeypatch):
    """Checks a download on this Mac waits in its job folder so the browser can save it (and show its popup)."""
    monkeypatch.setattr(webapp, "download_media", fake_download())
    job_id = start_local(client).get_json()["job_id"]
    job = store.get(job_id)
    assert job.saved_locally is False
    assert "clip.mp4" in os.listdir(store.folder(job_id))
    assert not (tmp_path / "Downloads").exists()
    assert client.get(f"/files/{job_id}/clip.mp4").data == b"bytes-clip.mp4"


def test_working_folder_is_outside_the_project():
    """Checks downloads no longer pile up inside the project's app/downloads folder."""
    app_dir = os.path.dirname(os.path.abspath(webapp.__file__))
    assert not os.path.abspath(webapp.DOWNLOAD_DIR).startswith(app_dir + os.sep)


def test_files_still_serves_jobs_saved_to_downloads_by_0_10_0(client, store, tmp_path):
    """Checks history entries from 0.10.0 (files in ~/Downloads) still work, and nothing else there is reachable."""
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "clip.mp4").write_bytes(b"old-version")
    (downloads / "private.pdf").write_bytes(b"secret")
    job = store.create("single", "video", {})
    store.update(job.id, status="done", saved_locally=True, files=["clip.mp4"])
    assert client.get(f"/files/{job.id}/clip.mp4").data == b"old-version"
    assert client.get(f"/files/{job.id}/private.pdf").status_code == 404


# ---------- Version ----------

def test_version_matches_changelog():
    """Checks the version shown on the page is the newest CHANGELOG entry, so a bump can't forget it."""
    import re
    import version
    changelog = os.path.join(os.path.dirname(os.path.abspath(webapp.__file__)), "..", "CHANGELOG.md")
    newest = re.search(r"^## \[(\d+\.\d+\.\d+)\]", open(changelog, encoding="utf-8").read(), re.M).group(1)
    assert version.__version__ == newest


def test_footer_shows_version(client):
    """Checks the page footer shows the app version."""
    import version
    assert f"v{version.__version__}".encode() in client.get("/").data


def test_private_links_are_refused_before_downloading(client, monkeypatch):
    """Checks a link to the home network is refused at once, with a plain message."""
    monkeypatch.setattr(webapp, "download_media", fake_download())
    response = start(client, url="http://192.168.0.1/")
    assert response.status_code == 400
    assert response.get_json() == {"error": "Links to private or local addresses aren't allowed"}


def test_private_links_get_no_preview(client):
    """Checks /info refuses a link to this Mac and says why."""
    response = client.post("/info", data={"url": "http://localhost:5050/stats"})
    assert response.get_json() == {"error": "Links to private or local addresses aren't allowed"}


def test_pages_send_security_headers(client):
    """Checks every response carries the security headers and a strict Content Security Policy."""
    for path in ("/", "/stats"):
        headers = client.get(path).headers
        csp = headers["Content-Security-Policy"]
        assert "script-src 'self'" in csp
        assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
        assert "frame-ancestors 'none'" in csp
        assert "connect-src 'self'" in csp
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_the_page_runs_no_outside_or_inline_scripts(client):
    """Checks the page only loads its own script and has no inline event handlers."""
    page = client.get("/").data.decode()
    assert "cdn.tailwindcss.com" not in page
    assert "onclick=" not in page
    assert "/static/tailwind.css" in page
