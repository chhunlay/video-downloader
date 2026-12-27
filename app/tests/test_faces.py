"""Tests for finding one person: the face module and the job, with the models faked."""

import hashlib
import io
import os
import zipfile

import numpy as np
import pytest
import requests
from PIL import Image

import app as webapp
import faces
from test_facebook_photos import ALBUM, client, facebook  # noqa: F401 (fixtures)

ANNA, SIMILAR, OTHER = [1.0, 0.0], [0.4, 0.9165], [0.0, 1.0]


def picture(size=(40, 20), kind="JPEG", **options):
    """An image file in memory."""
    data = io.BytesIO()
    Image.new("RGB", size, "red").save(data, kind, **options)
    data.seek(0)
    return data


# ---------- The face module ----------

def test_similarity_takes_the_best_face():
    """Checks a group photo counts when any face is the person, and no face never does."""
    assert faces.similarity([ANNA], [OTHER, ANNA]) == pytest.approx(1)
    assert faces.similarity([ANNA], []) == -1


def test_photos_open_upright_and_small():
    """Checks phone photos are turned the right way up and shrunk."""
    exif = Image.Exif()
    exif[0x0112] = 6  # turned 90 degrees
    assert faces.open_photo(picture((40, 20), exif=exif)).shape == (40, 20, 3)
    assert max(faces.open_photo(picture((4000, 1000))).shape) == faces.MAX_SIDE


def test_bad_photos_are_refused(monkeypatch):
    """Checks junk and picture bombs give a message, not a crash."""
    with pytest.raises(faces.FaceError, match="isn't a photo"):
        faces.open_photo(io.BytesIO(b"<svg onload=alert(1)>"))
    monkeypatch.setattr(faces, "MAX_PIXELS", 10)
    with pytest.raises(faces.FaceError, match="too big"):
        faces.open_photo(picture())


@pytest.mark.parametrize("found, message", [
    ([[]], "No clear face in photo 1"), ([[ANNA, OTHER]], "shows 2 faces"), ([[ANNA], [OTHER]], "Photo 2 looks like"),
])
def test_unusable_face_photos(monkeypatch, found, message):
    """
    Checks face photos with nobody, several people or different people are refused.

    Parameters:
    found (list): The faces in each photo.
    message (str): Part of the message.
    """
    finder = object.__new__(faces.FaceFinder)
    answers = iter(found)
    monkeypatch.setattr(finder, "faces", lambda photo: next(answers))
    with pytest.raises(faces.FaceError, match=message):
        finder.person([picture() for _ in found])


class ModelResponse:
    """Stands in for a model's download."""

    def __init__(self, body):
        """Stores the content."""
        self.body = body

    def __enter__(self):
        """Opens."""
        return self

    def __exit__(self, *args):
        """Closes."""

    def raise_for_status(self):
        """The answer is a success."""

    def iter_content(self, size):
        """Yields the content."""
        yield self.body


def test_models_are_downloaded_once_and_checked(monkeypatch, tmp_path):
    """Checks a model is kept only if it's exactly the expected file, and isn't fetched twice."""
    monkeypatch.setattr(faces, "MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(faces, "MODELS", {"m": ("https://x/m.onnx", hashlib.sha256(b"good").hexdigest())})
    monkeypatch.setattr(faces.requests, "get", lambda *a, **k: ModelResponse(b"changed"))
    with pytest.raises(faces.FaceError, match="damaged"):
        faces.model_paths()
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(faces.requests, "get", lambda *a, **k: ModelResponse(b"good"))
    faces.model_paths()
    monkeypatch.setattr(faces.requests, "get", lambda *a, **k: pytest.fail("fetched again"))
    assert faces.model_paths() == {"m": str(tmp_path / "m.onnx")}


def test_no_connection_for_the_models(monkeypatch, tmp_path):
    """Checks being offline the first time gives a message."""
    def offline(*args, **kwargs):
        raise requests.ConnectionError("offline")
    monkeypatch.setattr(faces, "MODEL_DIR", str(tmp_path))
    monkeypatch.setattr(faces.requests, "get", offline)
    with pytest.raises(faces.FaceError, match="connection"):
        faces.model_paths()


# ---------- The job ----------

@pytest.fixture
def people(monkeypatch):
    """
    Replaces the face models: photo 1 shows the person, 2 someone similar, 3 someone else.

    Returns:
    dict: Settings: "person_error", "search_error" and "found" (photo id -> faces).
    """
    settings = {"person_error": None, "search_error": None, "found": {"1": [ANNA], "2": [SIMILAR], "3": [OTHER]}}

    class FakeFinder:
        """Stands in for faces.FaceFinder."""

        def person(self, sources):
            """Describes the person."""
            assert all(os.path.isfile(s) for s in sources)
            if settings["person_error"]:
                raise settings["person_error"]
            return [ANNA for _ in sources]

        def faces(self, photo):
            """Describes a photo's faces."""
            if settings["search_error"]:
                raise settings["search_error"]
            return settings["found"][photo]

    def fake_open(path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    monkeypatch.setattr(webapp.faces, "FaceFinder", FakeFinder)
    monkeypatch.setattr(webapp.faces, "open_photo", fake_open)
    return settings


def search(client, photos=2):
    """Starts a person search with some face photos."""
    data = {"mode": "photos", "url": ALBUM, "who": "person", "faces": [(picture(), "../../x.jpg") for _ in range(photos)]}
    response = client.post("/download", data=data, content_type="multipart/form-data")
    return response, webapp.store.get(response.get_json().get("job_id"))


def test_finds_the_person_and_deletes_the_face_data(client, facebook, people):
    """Checks photos are sorted into found and not sure, and nothing about the face is kept."""
    _, job = search(client)
    assert job.status == "review"
    assert job.matches == {"match": ["0001_1.jpg"], "unsure": ["0002_2.jpg"]}
    assert "faces" not in job.options and not os.path.exists(webapp._person_folder(job.id))
    with open(os.path.join(webapp.store.folder(job.id), "job.json"), encoding="utf-8") as f:
        assert '"faces"' not in f.read()


def test_face_data_never_reaches_the_page(client, facebook, people):
    """Checks a running search doesn't send the face numbers to the browser."""
    people["search_error"] = RuntimeError("stop")
    _, job = search(client)
    assert job.options["faces"] and "options" not in job.public()


def test_downloading_the_picked_photos(client, facebook, people):
    """Checks the zip holds only what was picked, once."""
    _, job = search(client)
    url = f"/jobs/{job.id}/select"
    assert client.post(url, json={"photos": ["0002_2.jpg"]}).status_code == 204
    assert (job.status, job.item_index, job.files) == ("done", 1, ["Trip (one person).zip"])
    with zipfile.ZipFile(os.path.join(webapp.store.folder(job.id), job.files[0])) as z:
        assert z.namelist() == ["0002_2.jpg"]
    assert client.post(url, json={"photos": ["0002_2.jpg"]}).status_code == 409


def test_the_whole_album_instead(client, facebook, people):
    """Checks everything can still be downloaded after a search that found nobody."""
    people["found"] = {"1": [], "2": [], "3": [OTHER]}
    _, job = search(client)
    assert job.status == "review" and job.matches == {"match": [], "unsure": []}
    assert client.post(f"/jobs/{job.id}/select", json={"all": True}).status_code == 204
    assert (job.files, job.item_index) == (["Trip.zip"], 3)


@pytest.mark.parametrize("body", [None, [], {}, {"photos": []}, {"photos": "0001_1.jpg"}, {"photos": [1]}, {"all": "yes"},
                                  {"photos": ["0003_3.jpg"]}, {"photos": ["../job.json"]}, {"photos": [["x"]]}])
def test_bad_picks_are_refused(client, facebook, people, body):
    """
    Checks only photos from the result can be picked, and the job stays up for review.

    Parameters:
    body (object): The JSON sent.
    """
    _, job = search(client)
    assert client.post(f"/jobs/{job.id}/select", json=body).status_code == 400
    assert job.status == "review"


def test_only_photos_up_for_review_are_shown(client, facebook, people, monkeypatch):
    """Checks thumbnails can't be used to read other files, or photos of other people."""
    _, job = search(client)
    monkeypatch.setattr(webapp.faces, "thumbnail", lambda path: picture())
    good = client.get(f"/jobs/{job.id}/photos/0001_1.jpg")
    assert good.status_code == 200 and good.mimetype == "image/jpeg" and "private" in good.headers["Cache-Control"]
    for name in ("0003_3.jpg", "job.json", "..%2Fjob.json", "nope"):
        assert client.get(f"/jobs/{job.id}/photos/{name}").status_code == 404
    assert client.get(f"/jobs/{job.id}/photos/0001_1.jpg", environ_base={"REMOTE_ADDR": "203.0.113.9"}).status_code == 401


def test_a_bad_face_photo_stops_before_the_album(client, facebook, people):
    """Checks the user hears about it in seconds, with the uploads deleted."""
    people["person_error"] = faces.FaceError("No clear face in photo 1")
    _, job = search(client)
    assert (job.status, job.error, facebook["opened"]) == ("error", "No clear face in photo 1", [])
    assert not os.path.exists(webapp._person_folder(job.id))


@pytest.mark.parametrize("photos", [0, 6])
def test_the_number_of_face_photos(client, facebook, people, photos):
    """
    Checks a search needs 1 to 5 face photos.

    Parameters:
    photos (int): How many are sent.
    """
    response, _ = search(client, photos)
    assert response.status_code == 400 and "1 to 5" in response.get_json()["error"]


def test_a_failed_search_can_be_continued(client, facebook, people):
    """Checks the album isn't downloaded again when only the search failed."""
    people["search_error"] = RuntimeError("model broke")
    _, job = search(client)
    assert job.status == "paused"
    people["search_error"] = None
    assert client.post(f"/jobs/{job.id}/continue").status_code == 204
    assert job.status == "review" and job.matches["match"] == ["0001_1.jpg"]


def test_a_damaged_photo_is_reported(client, facebook, people, monkeypatch):
    """Checks one unreadable photo doesn't stop the search, and is mentioned."""
    opened = webapp.faces.open_photo

    def sometimes(path):
        if path.endswith("_3.jpg"):
            raise faces.FaceError("bad")
        return opened(path)
    monkeypatch.setattr(webapp.faces, "open_photo", sometimes)
    _, job = search(client)
    assert job.status == "review" and "1 photo couldn't be checked" in job.note


def test_a_restart_while_zipping_goes_back_to_review(client, facebook, people, store):
    """Checks picked photos can be picked again when the server stops at the wrong moment."""
    _, job = search(client)
    store.update(job.id, status="zipping")
    store.load()
    assert store.get(job.id).status == "review"


def test_a_failed_zip_goes_back_to_review(client, facebook, people, monkeypatch):
    """Checks a full disk while zipping doesn't lose the result."""
    _, job = search(client)

    def broken(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(webapp.zipfile, "ZipFile", broken)
    client.post(f"/jobs/{job.id}/select", json={"photos": ["0001_1.jpg"]})
    assert job.status == "review" and "zip" in job.note


def test_thumbnail_is_a_small_jpeg(tmp_path):
    """Checks the page gets a small, freshly made JPEG whatever the original was."""
    path = tmp_path / "a.png"
    path.write_bytes(picture((2000, 1000), "PNG").read())
    with Image.open(faces.thumbnail(str(path))) as small:
        assert small.format == "JPEG" and small.size == (360, 180)


def test_numbers_have_length_one():
    """Checks similarity of a normalised face with itself is 1, which the limits rely on."""
    face = (np.array([3.0, 4.0]) / 5).tolist()
    assert faces.similarity([face], [face]) == pytest.approx(1)
