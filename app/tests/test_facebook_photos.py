"""Tests for Facebook albums: links, reading, saving and the job, with Facebook faked."""

import os
import threading
import zipfile

import pytest
import requests
from gallery_dl import exception
from gallery_dl.extractor.message import Message

import app as webapp
import facebook_photos as fb
import stats
from linkcheck import BlockedLink

ALBUM = "https://www.facebook.com/media/set/?set=a.123"
JPEG = {"Content-Type": "image/jpeg"}


# ---------- Links ----------

@pytest.mark.parametrize("url", [
    ALBUM, ALBUM + "&type=3", "https://m.facebook.com/media/set/?set=a.123",
    "https://www.facebook.com/photo/?fbid=1&set=a.123", "https://www.facebook.com/photo.php?fbid=1",
    "https://www.facebook.com/nasa/posts/pfbid0abc", "https://www.facebook.com/nasa/photos",
    "https://www.facebook.com/share/p/1AbC/",
])
def test_album_links_are_accepted(url):
    """
    Checks every kind of photo link passes.

    Parameters:
    url (str): The link.
    """
    fb.check_link(url)


@pytest.mark.parametrize("url", [
    "", "hello", "https://www.facebook.com/", "https://www.facebook.com/nasa", "https://youtu.be/abc",
    "https://facebook.com.evil.example/media/set/?set=a.123", "https://evil.example/www.facebook.com/media/set/?set=a.1",
    "https://user@evil.example/?https://www.facebook.com/media/set/?set=a.1",
    "file:///etc/passwd", "http://127.0.0.1/media/set/?set=a.1", "ftp://www.facebook.com/media/set/?set=a.1",
])
def test_other_links_are_refused(url):
    """
    Checks look-alike hosts, other sites and local addresses never reach the reader.

    Parameters:
    url (str): The link.
    """
    with pytest.raises(BlockedLink):
        fb.check_link(url)


# ---------- Reading an album ----------

class FakeReader:
    """Stands in for gallery-dl's reader."""

    total = 3

    def __init__(self, ids, error=None):
        """
        Parameters:
        ids (list): The photo ids it finds.
        error (Exception/None): Raised after them.
        """
        self.ids, self.error = ids, error

    def __iter__(self):
        """Yields gallery-dl's messages."""
        for photo_id in self.ids:
            yield Message.Directory, "", {}
            yield Message.Url, f"https://x.fbcdn.net/{photo_id}.jpg", {
                "id": photo_id, "set_id": "a.123", "extension": "jpg", "title": "Trip"}
        if self.error:
            raise self.error


def read(monkeypatch, reader, **kwargs):
    """Lists the ids an Album yields from a fake reader."""
    monkeypatch.setattr(fb.Album, "_open", lambda self, url: reader)
    return [photo["id"] for photo in fb.Album(ALBUM, **kwargs)]


def test_reads_every_photo(monkeypatch):
    """Checks photos come in album order."""
    assert read(monkeypatch, FakeReader(["1", "2", "3"])) == ["1", "2", "3"]


def test_resuming_skips_the_last_photo_and_stops_after_a_full_circle(monkeypatch):
    """Checks continuing doesn't repeat photos when Facebook goes round to the start again."""
    assert read(monkeypatch, FakeReader(["2", "3", "4", "1", "2"]), resume=("2", "a.123"), known=["1", "2"]) == ["3", "4"]


@pytest.mark.parametrize("error, message", [
    (exception.AuthRequired(message="log in"), fb.LOGIN_NEEDED),
    (exception.AbortExtraction("blocked"), fb.BLOCKED),
    (requests.ConnectionError("offline"), fb.UNREACHABLE),
    (KeyError("fbid"), fb.UNREADABLE),
])
def test_errors_become_plain_sentences(monkeypatch, error, message):
    """
    Checks every way Facebook can fail gives a message for the page.

    Parameters:
    error (Exception): What the reader raises.
    message (str): What the user should see.
    """
    with pytest.raises(fb.AlbumStopped, match=message.split(".")[0]):
        read(monkeypatch, FakeReader([], error))


def test_a_share_link_must_lead_to_facebook(monkeypatch):
    """Checks a share link that redirects elsewhere isn't followed any further."""
    class Page:
        """Where the redirect ended."""
        url = "https://evil.example/media/set/?set=a.1"
    monkeypatch.setattr(fb._PhotoReader, "request", lambda self, url, **kwargs: Page)
    with pytest.raises(fb.AlbumStopped):
        list(fb.Album("https://www.facebook.com/share/p/1AbC/"))


# ---------- Saving a photo ----------

class FakeResponse:
    """Stands in for a photo's download."""

    def __init__(self, body=b"photo", status=200, headers=None):
        """
        Parameters:
        body (bytes): The content.
        status (int): The HTTP status.
        headers (dict/None): The headers.
        """
        self.body, self.status_code, self.headers = body, status, headers or JPEG

    def __enter__(self):
        """Opens."""
        return self

    def __exit__(self, *args):
        """Closes."""

    def raise_for_status(self):
        """Raises for error statuses."""
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, size):
        """Yields the content."""
        yield self.body


def test_saves_a_photo(monkeypatch, tmp_path):
    """Checks the file is written and no partial file is left."""
    monkeypatch.setattr(fb.requests, "get", lambda url, **kwargs: FakeResponse())
    fb.save_photo("https://scontent.fbcdn.net/a.jpg", str(tmp_path / "a.jpg"))
    assert [p.name for p in tmp_path.iterdir()] == ["a.jpg"]


@pytest.mark.parametrize("response", [
    FakeResponse(headers={"Content-Type": "text/html"}), FakeResponse(status=302), FakeResponse(status=403),
    FakeResponse(headers={**JPEG, "Content-Length": "99"}), FakeResponse(body=b"x" * 11),
])
def test_bad_photos_leave_nothing_behind(monkeypatch, tmp_path, response):
    """
    Checks pages, redirects, errors, cut-off and huge files aren't kept.

    Parameters:
    response (FakeResponse): What the server sends.
    """
    monkeypatch.setattr(fb, "MAX_PHOTO_BYTES", 10)
    monkeypatch.setattr(fb.requests, "get", lambda url, **kwargs: response)
    with pytest.raises((OSError, ValueError)):
        fb.save_photo("https://scontent.fbcdn.net/a.jpg", str(tmp_path / "a.jpg"))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("url", ["https://evil.example/a.jpg", "http://x.fbcdn.net/a.jpg", "https://evilfbcdn.net/a.jpg"])
def test_photos_only_come_from_facebook(monkeypatch, tmp_path, url):
    """
    Checks no other address is ever fetched.

    Parameters:
    url (str): The address.
    """
    monkeypatch.setattr(fb.requests, "get", lambda *a, **k: pytest.fail("fetched"))
    with pytest.raises(ValueError):
        fb.save_photo(url, str(tmp_path / "a.jpg"))


# ---------- The job ----------

@pytest.fixture
def client(store):
    """A client on this Mac, with the temp job store."""
    return webapp.app.test_client()


@pytest.fixture
def facebook(monkeypatch):
    """
    A fake Facebook: set "ids", "error" (raised after them), "total", "title" and "bad" (ids that can't be saved).

    Returns:
    dict: The settings, plus "opened": the (resume, known) of each Album made.
    """
    settings = {"ids": ["1", "2", "3"], "error": None, "total": 3, "title": "Trip", "bad": {}, "opened": []}

    class FakeAlbum:
        """Stands in for facebook_photos.Album."""

        def __init__(self, url, resume=None, known=()):
            """Records how it was opened."""
            settings["opened"].append((resume, set(known)))
            self.total, self.known = settings["total"], set(known)

        def __iter__(self):
            """Yields the photos not known yet, then the error."""
            for photo_id in settings["ids"]:
                if photo_id not in self.known:
                    yield {"id": photo_id, "set_id": "a.123", "url": photo_id, "extension": "jpg", "title": settings["title"]}
            if settings["error"]:
                raise settings["error"]

    def fake_save(url, path):
        if url in settings["bad"]:
            raise settings["bad"][url]
        with open(path, "wb") as f:
            f.write(url.encode())

    monkeypatch.setattr(webapp.facebook_photos, "Album", FakeAlbum)
    monkeypatch.setattr(webapp.facebook_photos, "save_photo", fake_save)
    return settings


def start(client):
    """Starts an album download; the worker runs at once in tests."""
    response = client.post("/download", data={"mode": "photos", "type": "photos", "url": ALBUM})
    assert response.status_code == 200
    return webapp.store.get(response.get_json()["job_id"])


def zipped(job):
    """The names in a finished job's zip."""
    with zipfile.ZipFile(os.path.join(webapp.store.folder(job.id), job.files[0])) as z:
        return z.namelist()


def test_a_whole_album(client, facebook):
    """Checks one zip with every photo in order, counted once, and the loose files gone."""
    job = start(client)
    assert (job.status, job.files, job.note, job.item_index) == ("done", ["Trip.zip"], None, 3)
    assert zipped(job) == ["0001_1.jpg", "0002_2.jpg", "0003_3.jpg"]
    assert not os.path.exists(os.path.join(webapp.store.folder(job.id), "photos"))
    counts = stats.summary(webapp.STATS_FILE)
    assert (counts["total"], counts["photos_percent"], counts["video_percent"]) == (1, 100, 0)
    assert counts["top_site"] == "Facebook"
    assert client.get(f"/files/{job.id}/Trip.zip").status_code == 200


def test_a_block_pauses_and_continue_finishes(client, facebook):
    """Checks nothing is lost or repeated when Facebook stops partway."""
    facebook.update(ids=["1", "2"], error=fb.AlbumStopped(fb.BLOCKED))
    job = start(client)
    assert (job.status, job.note, job.item_index, job.item_count) == ("paused", fb.BLOCKED, 2, 3)
    facebook.update(ids=["2", "3"], error=None)
    assert client.post(f"/jobs/{job.id}/continue").status_code == 204
    assert facebook["opened"][1] == (("2", "a.123"), {"1", "2"})
    assert job.status == "done" and zipped(job) == ["0001_1.jpg", "0002_2.jpg", "0003_3.jpg"]


def test_a_restart_can_be_continued(client, facebook, store):
    """Checks an album cut off by a server restart goes on, too."""
    facebook.update(ids=["1"], error=fb.AlbumStopped("x"))
    job = start(client)
    store.update(job.id, status="downloading")
    store.load()
    assert store.get(job.id).status == "interrupted"
    facebook.update(ids=["1", "2", "3"], error=None)
    assert client.post(f"/jobs/{job.id}/continue").status_code == 204
    assert store.get(job.id).status == "done"


def test_saving_part_of_an_album(client, facebook):
    """Checks a paused album can be zipped as it is, and says it isn't complete."""
    facebook.update(ids=["1", "2"], error=fb.AlbumStopped(fb.BLOCKED))
    job = start(client)
    assert client.post(f"/jobs/{job.id}/finish").status_code == 204
    assert job.status == "done" and "Not the whole album" in job.note and len(zipped(job)) == 2


def test_only_stopped_albums_with_photos_can_be_reopened(client, facebook, store):
    """Checks finished, running, empty, unknown and video jobs are refused, so no album runs twice."""
    done = start(client)
    video = store.create("single", "video", {})
    store.update(video.id, status="interrupted", item_index=1)
    empty = store.create("photos", "photos", {"url": ALBUM})
    store.update(empty.id, status="interrupted")
    running = store.create("photos", "photos", {"url": ALBUM})
    store.update(running.id, status="downloading", item_index=5)
    for job_id in (done.id, video.id, empty.id, running.id, "0" * 32, "nope"):
        for action in ("continue", "finish"):
            assert client.post(f"/jobs/{job_id}/{action}").status_code == 409


def test_a_private_album_is_an_error(client, facebook):
    """Checks an album with nothing to show fails with the reason."""
    facebook.update(ids=[], error=fb.AlbumStopped(fb.UNREADABLE))
    job = start(client)
    assert (job.status, job.error) == ("error", fb.UNREADABLE)


def test_a_photo_that_cannot_be_saved_is_skipped_and_listed(client, facebook):
    """Checks one bad photo doesn't stop the rest."""
    facebook["bad"] = {"2": ValueError("not a photo")}
    job = start(client)
    assert job.status == "done" and job.note is None
    assert zipped(job) == ["0001_1.jpg", "0002_3.jpg"]
    assert [item["url"] for item in job.failed_items] == ["https://www.facebook.com/photo/?fbid=2"]


def test_a_failed_photo_is_listed_once(client, facebook):
    """Checks looking again after the last photo doesn't list a bad photo twice."""
    facebook.update(total=9, bad={"3": ValueError("not a photo")})
    job = start(client)
    assert len(facebook["opened"]) == 2 and len(job.failed_items) == 1 and "Facebook lists 9" in job.note


def test_going_offline_pauses_instead_of_skipping(client, facebook):
    """Checks photos aren't lost when the connection drops while saving one."""
    facebook["bad"] = {"2": requests.ConnectionError("offline")}
    job = start(client)
    assert (job.status, job.item_index, job.failed_items) == ("paused", 1, [])


def test_missing_photos_are_reported(client, facebook):
    """Checks an album shorter than Facebook says isn't passed off as complete."""
    facebook["total"] = 5
    job = start(client)
    assert job.status == "done" and "Facebook lists 5" in job.note


def test_an_album_that_ends_early_is_looked_at_again(client, facebook, monkeypatch):
    """Checks the app goes on from the last photo by itself when Facebook ends an album too soon."""
    whole = webapp.facebook_photos.Album

    class EndsEarly(whole):
        """Shows two photos the first time, and everything after that."""

        def __iter__(self):
            """Yields the photos."""
            for n, photo in enumerate(super().__iter__()):
                if len(facebook["opened"]) == 1 and n == 2:
                    return
                yield photo

    monkeypatch.setattr(webapp.facebook_photos, "Album", EndsEarly)
    job = start(client)
    assert (job.status, job.note, len(zipped(job))) == ("done", None, 3)
    assert facebook["opened"][1] == (("2", "a.123"), {"1", "2"})


def test_an_unknown_total_is_said(client, facebook):
    """Checks a page's photos, which come without a total, aren't passed off as complete."""
    facebook["total"] = None
    job = start(client)
    assert job.status == "done" and "some may be missing" in job.note and job.item_count == 0


def test_stops_at_the_limit(client, facebook, monkeypatch):
    """Checks a huge album ends at the limit and says so."""
    monkeypatch.setattr(webapp, "MAX_PHOTOS", 2)
    job = start(client)
    assert job.status == "done" and "Stopped at 2" in job.note and len(zipped(job)) == 2


def test_a_full_disk_pauses(client, facebook, monkeypatch):
    """Checks a filling disk stops the album and keeps its photos."""
    free = iter([10 ** 12, 10 ** 12, 0])
    monkeypatch.setattr(webapp.shutil, "disk_usage", lambda path: type("Disk", (), {"free": next(free)}))
    job = start(client)
    assert job.status == "paused" and "disk" in job.note and job.item_index == 1


@pytest.mark.parametrize("title, name", [
    ("../../etc/passwd", "etc passwd.zip"), ("", "Facebook photos.zip"), ("...", "Facebook photos.zip"),
    ("ដំណើរ 2026", "ដំណើរ 2026.zip"), ("a" * 300, "a" * 80 + ".zip"),
])
def test_zip_names_are_safe(client, facebook, title, name):
    """
    Checks an album's title can't choose a path or a name the system refuses.

    Parameters:
    title (str): The album's title.
    name (str): The expected file name.
    """
    facebook["title"] = title
    assert start(client).files == [name]


def test_deleting_stops_the_album(client, facebook, store, monkeypatch):
    """Checks a cancelled album stops at the next photo and leaves no folder."""
    monkeypatch.setattr(webapp.facebook_photos, "save_photo",
                        lambda url, path: [store.delete(job_id) for job_id in list(store._jobs)])
    response = client.post("/download", data={"mode": "photos", "url": ALBUM})
    job_id = response.get_json()["job_id"]
    assert store.get(job_id) is None and not os.path.exists(store.folder(job_id))


def test_albums_do_not_hold_up_videos(client, facebook, monkeypatch):
    """Checks an album runs even while both video slots are taken."""
    full = threading.BoundedSemaphore(1)
    full.acquire()
    monkeypatch.setattr(webapp, "JOB_SLOTS", full)
    assert start(client).status == "done"


def test_the_form_refuses_other_links(client):
    """Checks a bad link is answered at once."""
    response = client.post("/download", data={"mode": "photos", "url": "https://youtu.be/abc"})
    assert response.status_code == 400 and "Facebook" in response.get_json()["error"]
