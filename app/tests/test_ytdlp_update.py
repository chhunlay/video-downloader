"""Tests for the yt-dlp update check, with pypi.org faked."""

import shlex
import sys

import pytest
import requests

import app as webapp
import ytdlp_update


class FakePypi:
    """Stands in for requests.get: answers with a version, or fails."""

    def __init__(self, answer):
        """
        Parameters:
        answer (object): The JSON to return, or an exception to raise.
        """
        self.answer = answer
        self.calls = []

    def __call__(self, url, **kwargs):
        """Records the call, then answers."""
        self.calls.append((url, kwargs))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self

    def raise_for_status(self):
        """The answer is a success."""

    def json(self):
        """Returns the answer."""
        return self.answer


@pytest.fixture
def check(monkeypatch):
    """Returns a function that checks for an update against a fake pypi.org."""
    def run(answer, installed="2026.12.12", now=0, checker=None):
        checker = checker or ytdlp_update.UpdateChecker()
        fake = FakePypi(answer)
        monkeypatch.setattr(ytdlp_update.requests, "get", fake)
        monkeypatch.setattr(ytdlp_update, "installed_version", lambda: installed)
        return checker.newer_version(now=now), fake, checker
    return run


def pypi(version):
    """The part of pypi.org's answer the check reads."""
    return {"info": {"version": version}}


@pytest.mark.parametrize("installed, latest, expected", [
    ("2026.12.12", "2027.1.5", "2027.1.5"),
    ("2026.12.12", "2026.12.12", None),
    ("2026.02.04", "2026.2.4", None),
    ("2026.9.30", "2026.10.1", "2026.10.1"),
    ("2026.12.12", "2026.12.12.1", "2026.12.12.1"),
    ("2027.01.05.232959", "2027.1.5", None),
])
def test_newer_version(check, installed, latest, expected):
    """
    Checks versions compare as numbers, however they're padded.

    Parameters:
    installed (str): yt-dlp's version here.
    latest (str): The version on pypi.org.
    expected (str/None): The version to warn about.
    """
    assert check(pypi(latest), installed)[0] == expected


@pytest.mark.parametrize("answer", [
    requests.ConnectionError("offline"), requests.Timeout("slow"), ValueError("not JSON"),
    {}, [], None, {"info": None}, pypi(None), pypi(""), pypi("<b>9999</b>"), pypi("9999.1.1\n"),
])
def test_no_warning_when_the_answer_is_unusable(check, answer):
    """
    Checks being offline, or a strange answer, never warns and never raises.

    Parameters:
    answer (object): What pypi.org answers or raises.
    """
    assert check(answer)[0] is None


def test_asks_at_most_once_a_day(check):
    """Checks the answer is remembered for a day, then asked for again."""
    latest, fake, checker = check(pypi("2027.1.5"), now=1000)
    assert latest and len(fake.calls) == 1
    latest, fake, _ = check(pypi("2027.2.1"), now=1000 + 86399, checker=checker)
    assert latest == "2027.1.5" and not fake.calls
    latest, fake, _ = check(pypi("2027.2.1"), now=1000 + 86400, checker=checker)
    assert latest == "2027.2.1" and len(fake.calls) == 1


def test_a_failed_check_is_retried_after_an_hour(check):
    """Checks opening the page offline doesn't hide the warning all day, or retry on every load."""
    error = requests.ConnectionError("offline")
    _, _, checker = check(error, now=1000)
    assert not check(pypi("2027.1.5"), now=1000 + 3599, checker=checker)[1].calls
    assert check(pypi("2027.1.5"), now=1000 + 3600, checker=checker)[0] == "2027.1.5"


def test_a_failed_check_keeps_the_known_version(check):
    """Checks a warning already found stays when the next day's check fails."""
    _, _, checker = check(pypi("2027.1.5"), now=0)
    assert check(requests.Timeout("slow"), now=86400, checker=checker)[0] == "2027.1.5"


def test_the_request_has_a_time_limit_and_no_details(check):
    """Checks the request can't hang and sends nothing but the address."""
    _, fake, _ = check(pypi("2027.1.5"))
    url, options = fake.calls[0]
    assert url == "https://pypi.org/pypi/yt-dlp/json"
    assert options == {"timeout": ytdlp_update.TIMEOUT}


def test_the_command_survives_spaces_in_the_path(monkeypatch):
    """Checks the command updates this app's Python, even in a folder like "Python Projects"."""
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "executable", "/Users/x/Python Projects/.venv/bin/python")
    assert shlex.split(ytdlp_update.update_command()) == [
        "/Users/x/Python Projects/.venv/bin/python", "-m", "pip", "install", "-U", "yt-dlp[default]"]


# ---------- The route ----------

@pytest.fixture
def newer(monkeypatch):
    """Makes the app believe a newer yt-dlp is out."""
    monkeypatch.setattr(webapp.ytdlp_update.checker, "newer_version", lambda: "2027.1.5")


def test_route_on_this_mac(store, newer):
    """Checks this Mac gets both versions and the command."""
    data = webapp.app.test_client().get("/yt-dlp-update").get_json()
    assert data == {"installed": ytdlp_update.installed_version(), "latest": "2027.1.5",
                    "command": ytdlp_update.update_command()}


def test_route_when_up_to_date(store, monkeypatch):
    """Checks nothing is reported when yt-dlp is current."""
    monkeypatch.setattr(webapp.ytdlp_update.checker, "newer_version", lambda: None)
    assert webapp.app.test_client().get("/yt-dlp-update").get_json() == {"latest": None}


def test_other_devices_are_not_told(store, newer):
    """Checks an unlocked phone doesn't see the notice, or this Mac's folder names."""
    client = webapp.app.test_client()
    client.set_cookie(webapp.access.COOKIE, webapp.access.cookie_value(webapp.ACCESS_CODE))
    response = client.get("/yt-dlp-update", environ_base={"REMOTE_ADDR": "203.0.113.9"})
    assert response.get_json() == {"latest": None}


def test_the_windows_app_does_not_check(store, newer, monkeypatch):
    """Checks the packaged .exe, which has no pip, shows no command that can't work."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert webapp.app.test_client().get("/yt-dlp-update").get_json() == {"latest": None}
