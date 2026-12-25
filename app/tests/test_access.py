"""Tests for the access code that guards the app from other devices."""

import os
import stat

import pytest

import access
import app as webapp

PHONE = "192.168.0.50"
CODE = "test-code-123"


@pytest.fixture
def client(store):
    """
    Gives a test client with a known access code and no unlock cookie.

    Parameters:
    store (JobStore): The temp store fixture from conftest.

    Returns:
    flask.testing.FlaskClient: The test client.
    """
    webapp.app.config["TESTING"] = True
    access.reset_attempts()
    return webapp.app.test_client()


def get(client, path="/", ip=PHONE, **kwargs):
    """
    GETs a path as a visitor at ip.

    Parameters:
    client (flask.testing.FlaskClient): The test client.
    path (str): The path, with any query string.
    ip (str): The visitor's address.

    Returns:
    flask.Response: The response.
    """
    return client.get(path, environ_base={"REMOTE_ADDR": ip}, **kwargs)


def test_this_mac_needs_no_code(client):
    """Checks a request from the Mac itself goes straight through."""
    assert get(client, ip="127.0.0.1").status_code == 200
    assert get(client, "/stats", ip="::1").status_code == 200


def test_another_device_sees_the_code_page(client):
    """Checks a phone without the code gets the code page, not the app."""
    response = get(client)
    assert response.status_code == 401
    assert b"access code" in response.data.lower()
    assert b'id="url"' not in response.data


def test_api_calls_without_the_code_are_refused(client):
    """Checks every route but the code page refuses a locked device."""
    for path in ("/stats", "/files/" + "a" * 32 + "/x.mp4"):
        response = get(client, path)
        assert response.status_code == 401
        assert response.get_json() == {"error": "Enter the access code first"}
    post = client.post("/download", data={"url": "https://x", "type": "video"},
                       environ_base={"REMOTE_ADDR": PHONE})
    assert post.status_code == 401
    lookup = client.post("/jobs/lookup", json={"ids": ["a" * 32]}, environ_base={"REMOTE_ADDR": PHONE})
    assert lookup.status_code == 401


def test_tunnel_requests_are_not_treated_as_local(client):
    """Checks a request through cloudflared (which connects from localhost) still needs the code."""
    for header in ("Cf-Connecting-IP", "X-Forwarded-For", "Forwarded", "Cf-Ray"):
        response = get(client, ip="127.0.0.1", headers={header: "198.51.100.7"})
        assert response.status_code == 401, header


def test_the_code_link_unlocks_the_device_and_hides_the_code(client):
    """Checks /?code= sets the unlock cookie and redirects to a clean address."""
    response = get(client, f"/?code={CODE}")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert CODE not in cookie
    assert get(client).status_code == 200
    assert get(client, "/stats").status_code == 200


def test_the_code_form_unlocks_the_device(client):
    """Checks typing the code into the page works too."""
    response = client.post("/unlock", data={"code": f"  {CODE} "}, environ_base={"REMOTE_ADDR": PHONE})
    assert response.status_code == 302
    assert get(client).status_code == 200


def test_a_wrong_code_is_refused(client):
    """Checks a wrong code leaves the device locked."""
    response = client.post("/unlock", data={"code": "nope"}, environ_base={"REMOTE_ADDR": PHONE})
    assert response.status_code == 401
    assert b"wrong" in response.data.lower()
    assert get(client).status_code == 401


def test_a_forged_cookie_is_refused(client):
    """Checks a made-up cookie value doesn't unlock anything."""
    client.set_cookie(access.COOKIE, "0" * 64)
    assert get(client).status_code == 401


def test_guessing_is_slowed_down(client):
    """Checks too many wrong codes from one device are blocked for a while, even the right one."""
    for _ in range(access.MAX_FAILURES):
        client.post("/unlock", data={"code": "guess"}, environ_base={"REMOTE_ADDR": PHONE})
    response = client.post("/unlock", data={"code": CODE}, environ_base={"REMOTE_ADDR": PHONE})
    assert response.status_code == 429
    # Another device isn't blocked
    other = client.post("/unlock", data={"code": CODE}, environ_base={"REMOTE_ADDR": "192.168.0.51"})
    assert other.status_code == 302


def test_a_tunnel_visitor_cannot_dodge_the_limit_with_a_fake_header(client):
    """Checks a LAN device can't reset its limit by sending a made-up Cf-Connecting-IP."""
    for i in range(access.MAX_FAILURES):
        client.post("/unlock", data={"code": "guess"}, headers={"Cf-Connecting-IP": f"10.0.0.{i}"},
                    environ_base={"REMOTE_ADDR": PHONE})
    response = client.post("/unlock", data={"code": CODE}, headers={"Cf-Connecting-IP": "10.9.9.9"},
                           environ_base={"REMOTE_ADDR": PHONE})
    assert response.status_code == 429


def test_static_files_load_without_the_code(client):
    """Checks the code page's own styles and script still load on a locked device."""
    assert get(client, "/static/style.css").status_code == 200


def test_other_websites_cannot_post_to_this_mac(client):
    """Checks a page on another site can't start a download on localhost (CSRF)."""
    response = client.post("/download", data={"url": "https://x", "type": "video"},
                           headers={"Origin": "https://evil.example"},
                           environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert response.status_code == 403


def test_the_app_itself_can_post(client, monkeypatch):
    """Checks the app's own page, served from this Mac, may still post."""
    monkeypatch.setattr(webapp, "get_video_info", lambda url: {"title": "t"})
    for origin in ("http://localhost:5050", "http://127.0.0.1:5050"):
        response = client.post("/info", data={"url": "https://example.com/v"}, headers={"Origin": origin},
                               environ_base={"REMOTE_ADDR": "127.0.0.1"})
        assert response.status_code == 200, origin


def test_huge_requests_are_refused(client):
    """Checks a request body over the limit is rejected before it's read."""
    response = client.post("/download", data={"urls": "x" * (2 * 1024 * 1024)},
                           environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert response.status_code == 413


def test_the_code_is_made_once_and_kept_private(tmp_path, monkeypatch):
    """Checks a new code is saved with owner-only permissions and reused next time."""
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    path = tmp_path / "access-code"
    first = access.load_or_create_code(str(path))
    assert len(first) >= 12
    assert access.load_or_create_code(str(path)) == first
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_the_code_can_come_from_the_environment(tmp_path, monkeypatch):
    """Checks ACCESS_CODE in .env wins over the saved file."""
    monkeypatch.setenv("ACCESS_CODE", "my-own-long-code")
    assert access.load_or_create_code(str(tmp_path / "access-code")) == "my-own-long-code"


def test_the_page_never_shows_the_code(client, monkeypatch):
    """Checks neither the Mac's page nor an unlocked phone's page contains the access code."""
    monkeypatch.setattr(access, "local_hostname", lambda: "Tips-MacBook.local")
    assert CODE not in get(client, ip="127.0.0.1").data.decode()
    get(client, f"/?code={CODE}")
    assert CODE not in get(client).data.decode()


def test_unlocking_keeps_a_shared_link(client):
    """Checks /?text=...&code=... unlocks and keeps the shared text for the page."""
    response = get(client, f"/?text=Song%20https%3A%2F%2Fyoutu.be%2Fx&code={CODE}")
    assert response.status_code == 302
    assert response.headers["Location"] == "/?text=Song+https%3A%2F%2Fyoutu.be%2Fx"


def test_typing_the_code_returns_to_the_shared_link(client):
    """Checks the code form sends the device back to the page it tried to open."""
    page = get(client, "/?url=https%3A%2F%2Fyoutu.be%2Fx").data.decode()
    assert 'name="next" value="/?url=https%3A%2F%2Fyoutu.be%2Fx"' in page
    response = client.post("/unlock", data={"code": CODE, "next": "/?url=https%3A%2F%2Fyoutu.be%2Fx"},
                           environ_base={"REMOTE_ADDR": PHONE})
    assert response.headers["Location"] == "/?url=https%3A%2F%2Fyoutu.be%2Fx"


def test_unlocking_never_redirects_to_another_site(client):
    """Checks a crafted next= can't send the visitor elsewhere (open redirect)."""
    for bad in ("https://evil.example/", "//evil.example/", "/\\evil.example", "javascript:alert(1)"):
        response = client.post("/unlock", data={"code": CODE, "next": bad}, environ_base={"REMOTE_ADDR": PHONE})
        assert response.headers["Location"] == "/", bad


def test_the_phone_link_uses_the_name_before_the_address(monkeypatch):
    """Checks the terminal's phone link has the address only when the computer has no .local name."""
    assert webapp.phone_link_for_this_mac() is None
    monkeypatch.setattr(access, "lan_address", lambda: "192.168.0.107")
    assert webapp.phone_link_for_this_mac() == f"http://192.168.0.107:5050/?code={CODE}"
    monkeypatch.setattr(access, "local_hostname", lambda: "Tips-MacBook.local")
    assert webapp.phone_link_for_this_mac() == f"http://Tips-MacBook.local:5050/?code={CODE}"
