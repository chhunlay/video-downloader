"""Fixtures shared by the app tests."""

import pytest

import access
import linkcheck
import app as webapp
from jobs import JobStore

# The access code every test runs with; test_access.py checks how it's used
TEST_CODE = "test-code-123"


@pytest.fixture(autouse=True)
def known_access_code(monkeypatch):
    """
    Gives the app a fixed access code, a fresh wrong-guess counter and no real network names.

    Parameters:
    monkeypatch (pytest.MonkeyPatch): pytest's patcher.
    """
    monkeypatch.setattr(webapp, "ACCESS_CODE", TEST_CODE)
    access.reset_attempts()
    # Never depend on this machine's real name or network; tests that need them set their own
    monkeypatch.setattr(access, "local_hostname", lambda: None)
    monkeypatch.setattr(access, "lan_address", lambda: None)
    # No real DNS in tests: names don't resolve unless a test says so (IP links are still checked)
    monkeypatch.setattr(linkcheck, "_resolve", lambda host: [])


class InlineThread:
    """Runs the target right away instead of on a real thread."""

    def __init__(self, target, args):
        """
        Stores the target and its arguments.

        Parameters:
        target (callable): The function to run.
        args (tuple): Its positional arguments.
        """
        self.target, self.args = target, args

    def start(self):
        """Runs the target now."""
        self.target(*self.args)


@pytest.fixture
def store(tmp_path, tmp_path_factory, monkeypatch):
    """
    Gives the app a job store in a temp folder and runs workers synchronously.

    Parameters:
    tmp_path (pathlib.Path): pytest's temp folder.
    tmp_path_factory (pytest.TempPathFactory): Makes the separate stats folder.
    monkeypatch (pytest.MonkeyPatch): pytest's patcher.

    Returns:
    JobStore: The store the app now uses.
    """
    job_store = JobStore(str(tmp_path))
    monkeypatch.setattr(webapp, "store", job_store)
    monkeypatch.setattr(webapp.threading, "Thread", InlineThread)

    def no_real_downloads(*args, **kwargs):
        raise AssertionError("a test reached the real download_media")

    # Tests that download replace this with a fake; the rest must never hit the network
    monkeypatch.setattr(webapp, "download_media", no_real_downloads)
    # Never touch the real ~/Downloads
    monkeypatch.setattr(webapp, "SAVE_DIR", str(tmp_path / "Downloads"))
    # Never touch the real stats file; kept outside the store folder like the real one
    monkeypatch.setattr(webapp, "STATS_FILE", str(tmp_path_factory.mktemp("stats") / "stats.jsonl"))
    return job_store


