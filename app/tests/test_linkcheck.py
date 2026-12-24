"""Tests for linkcheck.py: links that would make this Mac fetch its own network are refused."""

import pytest

import linkcheck


@pytest.fixture
def dns(monkeypatch):
    """
    Lets each test say what a name resolves to.

    Parameters:
    monkeypatch (pytest.MonkeyPatch): pytest's patcher.

    Returns:
    dict: name -> list of addresses; names not in it don't resolve.
    """
    table = {}
    monkeypatch.setattr(linkcheck, "_resolve", lambda host: table.get(host, []))
    return table


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc",
    "http://youtu.be/abc",
    "https://www.tiktok.com/@u/video/1",
])
def test_public_links_pass(dns, url):
    """
    Checks ordinary links to public sites are allowed.

    Parameters:
    dns (dict): The fake resolver table.
    url (str): The link.
    """
    dns.update({"www.youtube.com": ["142.250.1.1"], "youtu.be": ["142.250.1.2"],
                "www.tiktok.com": ["2600:1406::1"]})
    linkcheck.check_public_link(url)


@pytest.mark.parametrize("url", [
    "http://localhost:5050/stats",
    "http://127.0.0.1/",
    "http://[::1]:8080/",
    "http://192.168.0.1/",
    "http://10.0.0.5/admin",
    "http://172.16.3.4/",
    "http://169.254.169.254/latest/meta-data/",
    "http://0.0.0.0/",
    "http://[fe80::1]/",
    "http://[::ffff:127.0.0.1]/",
    "http://2130706433/",
])
def test_private_addresses_are_refused(dns, url):
    """
    Checks links to this Mac, the home network and cloud metadata addresses are refused.

    Parameters:
    dns (dict): The fake resolver table.
    url (str): The link.
    """
    with pytest.raises(linkcheck.BlockedLink):
        linkcheck.check_public_link(url)


def test_a_name_that_points_inside_is_refused(dns):
    """Checks a public-looking name that resolves to a private address is refused."""
    dns["router.example.com"] = ["93.184.216.34", "192.168.0.1"]
    with pytest.raises(linkcheck.BlockedLink):
        linkcheck.check_public_link("https://router.example.com/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/x", "javascript:alert(1)", "example.com/v"])
def test_only_web_links_are_allowed(dns, url):
    """
    Checks other kinds of links are refused.

    Parameters:
    dns (dict): The fake resolver table.
    url (str): The link.
    """
    with pytest.raises(linkcheck.BlockedLink):
        linkcheck.check_public_link(url)


def test_a_name_that_does_not_resolve_is_left_to_the_downloader(dns):
    """Checks an unknown name passes; it can't reach anything, and yt-dlp reports it properly."""
    linkcheck.check_public_link("https://no-such-site.invalid/v")


def test_the_message_is_plain(dns):
    """Checks the refusal reads well on the page."""
    with pytest.raises(linkcheck.BlockedLink, match="private"):
        linkcheck.check_public_link("http://192.168.0.1/")
