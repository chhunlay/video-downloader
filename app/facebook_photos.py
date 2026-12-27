"""Finds and saves the photos of a public Facebook album or post, using gallery-dl's Facebook reader."""

import os
import re
from urllib.parse import urlsplit

import requests
from gallery_dl import config, exception
from gallery_dl.extractor import facebook
from gallery_dl.extractor.message import Message

from linkcheck import BlockedLink, check_public_link

MAX_PHOTO_BYTES = 50 * 1024 * 1024
PHOTO_TIMEOUT = 30
SAVE_ATTEMPTS = 2

NOT_AN_ALBUM = ("Paste a Facebook album, post or photo link. "
                "To find an album's link, open the album on Facebook and copy the address")
LOGIN_NEEDED = "Facebook asks for a login to see these photos. Only public ones can be downloaded"
BLOCKED = "Facebook has stopped showing photos for now. Wait an hour or so, then continue"
UNREACHABLE = "Couldn't reach Facebook. Check the connection, then try again"
UNREADABLE = "Couldn't read this album. It may be private or deleted, or have no photos"

# A short wait when Facebook says "too many requests"; the job pauses if that isn't enough
for _key, _value in (("retries", 2), ("timeout", PHOTO_TIMEOUT), ("sleep-429", 20),
                     ("fallback-retries", 1), ("input", False)):
    config.set(("extractor", "facebook"), _key, _value)


class AlbumStopped(Exception):
    """The album can't be read, or not any further; the message is shown to the user."""


def _on_facebook(url):
    """True for an http(s) link to facebook.com itself or one of its subdomains."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme in ("http", "https") and (host == "facebook.com" or host.endswith(".facebook.com"))


def _is_share_link(url):
    """True for the short links Facebook's Share button makes, which only redirect."""
    return urlsplit(url).path.startswith("/share/")


class _CountsPhotos:
    """Added to gallery-dl's readers: notes how many photos Facebook says there are."""

    total = None

    def parse_set_page(self, set_page):
        """Reads an album page; raises when it shows no photo, as private ones do."""
        data = super().parse_set_page(set_page)
        if not data["first_photo_id"]:
            raise AlbumStopped(UNREADABLE)
        count = re.search(r'"media":\{"count":(\d+)\}', set_page)
        if count and self.total is None:
            self.total = int(count[1])
        return data


class _AlbumReader(_CountsPhotos, facebook.FacebookSetExtractor):
    """Reads albums and posts."""

    def parse_post_page(self, post_page):
        """Reads a post page; raises when the post has no photo."""
        post = super().parse_post_page(post_page)
        if not post["post_photo"]:
            raise AlbumStopped(UNREADABLE)
        if post["set_id"]:
            count = re.search(r'"all_subattachments":\{"count":(\d+)', post_page)
            self.total = int(count[1]) if count else None
        else:
            self.total = 1  # its album page, read next, counts the whole album
        return post


class _PageReader(_CountsPhotos, facebook.FacebookPhotosExtractor):
    """Reads a page's or profile's "Photos" tab."""


class _PhotoReader(facebook.FacebookPhotoExtractor):
    """Reads a link to one photo."""

    total = 1


def _reader_for(url):
    """
    Picks gallery-dl's reader for a link.

    Parameters:
    url (str): The link.

    Returns:
    Extractor/None: The reader, or None when the link isn't an album, post or photo.
    """
    if not _on_facebook(url):
        return None
    for reader in (_AlbumReader, _PhotoReader, _PageReader):
        found = reader.from_url(url)
        if found:
            return found
    return None


def check_link(url):
    """
    Refuses links that can't be a Facebook album, without going online.

    Parameters:
    url (str): The link the user sent.

    Raises:
    linkcheck.BlockedLink: With a message for the page.
    """
    check_public_link(url)
    if not (_on_facebook(url) and (_is_share_link(url) or _reader_for(url))):
        raise BlockedLink(NOT_AN_ALBUM)


class Album:
    """The photos behind one link, found one by one as they're iterated."""

    def __init__(self, url, resume=None, known=()):
        """
        Parameters:
        url (str): A link that passed check_link().
        resume (tuple/None): (photo id, set id) of the last photo saved, to go on from there.
        known (iterable): Ids of the photos already saved; they aren't returned again.
        """
        if resume:
            url = f"https://www.facebook.com/photo/?fbid={resume[0]}&set={resume[1]}&setextract"
        self.url = url
        self.resume_id = resume[0] if resume else None
        self.known = set(known)
        self.total = None

    def __iter__(self):
        """
        Finds the photos in album order; Facebook only shows one per page, so about one a second.

        Yields:
        dict: "id", "set_id", "url", "extension" and "title" of each photo.

        Raises:
        AlbumStopped: When Facebook won't show the album, or no more of it.
        """
        try:
            yield from self._photos(self._open(self.url))
        except AlbumStopped:
            raise
        except exception.AuthRequired as e:
            raise AlbumStopped(LOGIN_NEEDED) from e
        except exception.AbortExtraction as e:
            raise AlbumStopped(BLOCKED) from e
        except exception.HttpError as e:
            raise AlbumStopped(BLOCKED if getattr(e, "status", 0) == 429 else UNREACHABLE) from e
        except requests.RequestException as e:
            raise AlbumStopped(UNREACHABLE) from e
        except (exception.GalleryDLException, LookupError, ValueError, TypeError, AttributeError) as e:
            # The page wasn't what gallery-dl expects: no album there, or Facebook changed it
            raise AlbumStopped(UNREADABLE) from e

    def _open(self, url):
        """Picks the reader, following a share link to the album or post behind it."""
        if _is_share_link(url):
            opener = _PhotoReader.from_url("https://www.facebook.com/photo/?fbid=1")
            opener.initialize()
            url = opener.request(url).url
            if urlsplit(url).path.startswith("/login"):
                raise AlbumStopped(LOGIN_NEEDED)
        reader = _reader_for(url)
        if reader is None:
            raise AlbumStopped(NOT_AN_ALBUM)
        return reader

    def _photos(self, reader):
        """Turns gallery-dl's messages into photos, skipping videos and those already saved."""
        for kind, url, data in reader:
            if kind != Message.Url or not url.startswith("https://") or not data.get("id"):
                continue
            self.total = reader.total
            if data["id"] in self.known:
                if data["id"] != self.resume_id:
                    return  # back at the album's start: everything has been seen
                continue
            yield {
                "id": data["id"],
                "set_id": data.get("set_id") or "",
                "url": url,
                "extension": data.get("extension") or "jpg",
                "title": data.get("title") or data.get("username") or "",
            }


def save_photo(url, path):
    """
    Downloads one photo; path only appears once it's complete.

    Parameters:
    url (str): The photo's address from Album.
    path (str): Where to save it.

    Raises:
    OSError/ValueError: When it can't be fetched (requests' errors are OSErrors) or isn't a photo.
    """
    parts = urlsplit(url)
    if parts.scheme != "https" or not (parts.hostname or "").endswith(".fbcdn.net"):
        raise ValueError("Not a Facebook photo address")
    part_path = path + ".part"
    try:
        for attempt in range(1, SAVE_ATTEMPTS + 1):
            try:
                _fetch(url, part_path)
                break
            except requests.RequestException:
                if attempt == SAVE_ATTEMPTS:
                    raise
        os.replace(part_path, path)
    finally:
        if os.path.exists(part_path):
            os.remove(part_path)


def _fetch(url, path):
    """Streams one photo to a file, refusing anything that isn't an image or is far too big."""
    with requests.get(url, stream=True, timeout=PHOTO_TIMEOUT, allow_redirects=False) as response:
        response.raise_for_status()
        if response.status_code != 200 or not response.headers.get("Content-Type", "").startswith("image/"):
            raise ValueError("Facebook didn't send a photo")
        size = 0
        with open(path, "wb") as f:
            for chunk in response.iter_content(64 * 1024):
                size += len(chunk)
                if size > MAX_PHOTO_BYTES:
                    raise ValueError("The photo is too big")
                f.write(chunk)
        expected = response.headers.get("Content-Length", "")
        if expected.isdigit() and "Content-Encoding" not in response.headers and size != int(expected):
            raise requests.ConnectionError("The photo stopped halfway")
