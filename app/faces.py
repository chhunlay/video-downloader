"""Finds one person in photos, entirely on this computer, with OpenCV's face models."""

import hashlib
import io
import os
import threading

import cv2
import numpy as np
import requests
from PIL import Image, ImageOps

import stats

MODEL_DIR = os.path.join(os.path.dirname(stats.STATS_FILE), "models")
_ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"
# name -> (address, SHA-256): a changed or damaged file is refused
MODELS = {
    "detector": (f"{_ZOO}/face_detection_yunet/face_detection_yunet_2023mar.onnx", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    "recognizer": (f"{_ZOO}/face_recognition_sface/face_recognition_sface_2021dec.onnx", "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"),
}
MODEL_TIMEOUT = 30

# Photos are shrunk to this before looking for faces; bigger is slower and finds little more
MAX_SIDE = 1600
MAX_PIXELS = 100_000_000
# Faces narrower than this many pixels are too blurry to tell people apart
MIN_FACE = 30
FACE_CONFIDENCE = 0.8

# How alike two faces are, from -1 to 1. Measured on LFW: see docs/decisions/0006
MATCH = 0.45
UNSURE = 0.33

_download_lock = threading.Lock()


class FaceError(Exception):
    """The face photos or the face check can't be used; the message is shown to the user."""


def _is_model(path, sha256):
    """True when the file is there and exactly the expected one."""
    if not os.path.exists(path):
        return False
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == sha256


def model_paths():
    """
    The face models' files, downloading them (39 MB) the first time.

    Returns:
    dict: Model name -> path.

    Raises:
    FaceError: When they can't be downloaded or aren't the expected files.
    """
    paths = {}
    with _download_lock:
        os.makedirs(MODEL_DIR, exist_ok=True)
        for name, (url, sha256) in MODELS.items():
            path = paths[name] = os.path.join(MODEL_DIR, url.rsplit("/", 1)[1])
            if _is_model(path, sha256):
                continue
            part = path + ".part"
            try:
                with requests.get(url, stream=True, timeout=MODEL_TIMEOUT) as response:
                    response.raise_for_status()
                    with open(part, "wb") as f:
                        for chunk in response.iter_content(256 * 1024):
                            f.write(chunk)
            except (requests.RequestException, OSError) as e:
                raise FaceError("Couldn't download the face finder. Check the connection, then try again") from e
            if not _is_model(part, sha256):
                os.remove(part)
                raise FaceError("The face finder's download was damaged. Try again")
            os.replace(part, path)
    return paths


def open_photo(source):
    """
    Opens a photo the right way up, at most MAX_SIDE pixels, as OpenCV wants it.

    Parameters:
    source (str/file): A path or an open file.

    Returns:
    numpy.ndarray: The BGR picture.

    Raises:
    FaceError: When it isn't a readable picture.
    """
    try:
        with Image.open(source) as image:
            if image.width * image.height > MAX_PIXELS:
                raise FaceError("That photo is too big")
            image.draft("RGB", (MAX_SIDE, MAX_SIDE))  # JPEGs decode straight to a smaller size
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            return np.asarray(image)[:, :, ::-1].copy()
    except FaceError:
        raise
    except Exception as e:  # Pillow raises many kinds for damaged files
        raise FaceError("That file isn't a photo this app can read") from e


def thumbnail(path, side=360):
    """
    Makes a small JPEG of a photo for the page.

    Parameters:
    path (str): The photo.
    side (int): Its longest side in pixels.

    Returns:
    io.BytesIO: The JPEG.
    """
    image = Image.fromarray(open_photo(path)[:, :, ::-1])
    image.thumbnail((side, side))
    data = io.BytesIO()
    image.save(data, "JPEG", quality=80)
    data.seek(0)
    return data


class FaceFinder:
    """Turns the faces in photos into numbers that can be compared. Use one per thread."""

    def __init__(self):
        """Loads the models, downloading them the first time."""
        paths = model_paths()
        self._detector = cv2.FaceDetectorYN.create(paths["detector"], "", (320, 320), FACE_CONFIDENCE)
        self._recognizer = cv2.FaceRecognizerSF.create(paths["recognizer"], "")

    def faces(self, picture):
        """
        Describes every face that's big enough.

        Parameters:
        picture (numpy.ndarray): From open_photo().

        Returns:
        list: One list of numbers per face, of length 1, so faces compare by dot product.
        """
        height, width = picture.shape[:2]
        self._detector.setInputSize((width, height))
        _, found = self._detector.detect(picture)
        described = []
        for face in found if found is not None else []:
            if face[2] < MIN_FACE:
                continue
            numbers = self._recognizer.feature(self._recognizer.alignCrop(picture, face)).flatten()
            described.append((numbers / np.linalg.norm(numbers)).tolist())
        return described

    def person(self, sources):
        """
        Describes one person from photos of only them.

        Parameters:
        sources (list): Paths or open files.

        Returns:
        list: One face description per photo.

        Raises:
        FaceError: When a photo has no face, several, or seems to be of someone else.
        """
        person = []
        for number, source in enumerate(sources, 1):
            faces = self.faces(open_photo(source))
            if not faces:
                raise FaceError(f"No clear face in photo {number} of the person. Use a front-facing one")
            if len(faces) > 1:
                raise FaceError(f"Photo {number} of the person shows {len(faces)} faces. Crop it to only them")
            if person and similarity(person, faces) < UNSURE:
                raise FaceError(f"Photo {number} looks like a different person from the others")
            person += faces
        return person


def similarity(person, faces):
    """
    How alike a person and the most similar face in a photo are.

    Parameters:
    person (list): From FaceFinder.person().
    faces (list): From FaceFinder.faces().

    Returns:
    float: From -1 to 1; -1 when the photo has no face.
    """
    if not person or not faces:
        return -1.0
    return float((np.asarray(person) @ np.asarray(faces).T).max())
