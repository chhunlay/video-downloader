"""Checks pypi.org for a newer yt-dlp: old versions stop working when sites change."""

import re
import shlex
import subprocess
import sys
import threading
import time

import requests
import yt_dlp.version

PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"
TIMEOUT = 5
CHECK_SECONDS = 24 * 3600
RETRY_SECONDS = 3600

_VERSION_RE = re.compile(r"\d{4}(\.\d{1,6}){2,3}")


def installed_version():
    """The yt-dlp version this app is running."""
    return yt_dlp.version.__version__


def update_command():
    """
    The command that updates yt-dlp for the Python running this app, from any folder.

    Returns:
    str: The command. [default] also brings the matching yt-dlp-ejs, which YouTube needs.
    """
    command = [sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"]
    return subprocess.list2cmdline(command) if sys.platform == "win32" else shlex.join(command)


def _as_numbers(version):
    """Turns "2026.02.04" into (2026, 2, 4); pypi.org drops the zeros, yt-dlp keeps them."""
    return tuple(int(part) for part in version.split("."))


def _fetch_latest():
    """
    Asks pypi.org for the newest yt-dlp.

    Returns:
    str/None: The version, or None when offline or the answer isn't a version.
    """
    try:
        response = requests.get(PYPI_URL, timeout=TIMEOUT)
        response.raise_for_status()
        latest = response.json()["info"]["version"]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return None
    return latest if isinstance(latest, str) and _VERSION_RE.fullmatch(latest) else None


class UpdateChecker:
    """Remembers the newest version, so pypi.org is asked once a day and not on every page load."""

    def __init__(self):
        """Starts with nothing known."""
        self._lock = threading.Lock()
        self._latest = None
        self._next_check = None

    def newer_version(self, now=None):
        """
        Finds out whether a newer yt-dlp is out.

        Parameters:
        now (float/None): Seconds on a steady clock; defaults to now.

        Returns:
        str/None: The newer version, or None when up to date or unknown.
        """
        now = time.monotonic() if now is None else now
        with self._lock:
            if self._next_check is None or now >= self._next_check:
                fetched = _fetch_latest()
                self._latest = fetched or self._latest
                self._next_check = now + (CHECK_SECONDS if fetched else RETRY_SECONDS)
            latest = self._latest
        if latest and _as_numbers(latest) > _as_numbers(installed_version()):
            return latest
        return None


checker = UpdateChecker()
