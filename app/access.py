"""The access code that keeps other devices out unless you've let them in.

The app listens on the whole Wi-Fi network (so your phone can use it) and,
with --tunnel, on a public link. Without a code, anyone on the same network or
anyone who found the link could download through this Mac, see what you
downloaded and delete it. Requests from the Mac itself need no code.
"""

import hashlib
import hmac
import ipaddress
import os
import secrets
import socket
import threading
import subprocess
import sys
import time
from urllib.parse import urlencode

COOKIE = "vd_access"
# How long a phone stays unlocked
COOKIE_DAYS = 30
# Wrong codes allowed from one device before it must wait
MAX_FAILURES = 10
WINDOW_SECONDS = 15 * 60

# cloudflared connects from localhost, so tunnel visitors look local; these
# headers give them away. A request carrying any of them is never "this Mac".
_PROXY_HEADERS = ("Cf-Connecting-IP", "Cf-Ray", "X-Forwarded-For", "Forwarded", "X-Real-IP")

_failures = {}
_lock = threading.Lock()


def load_or_create_code(path):
    """
    Returns the access code: ACCESS_CODE from the environment, else the saved one, else a new one.

    A new code is saved with owner-only permissions so it stays the same
    across restarts and phones stay unlocked.

    Parameters:
    path (str): Where the generated code is kept.

    Returns:
    str: The code.
    """
    from_env = (os.environ.get("ACCESS_CODE") or "").strip()
    if from_env:
        return from_env
    try:
        with open(path, encoding="utf-8") as f:
            saved = f.read().strip()
        if saved:
            return saved
    except FileNotFoundError:
        pass
    code = secrets.token_urlsafe(12)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(code)
    return code


def cookie_value(code):
    """
    The unlock cookie for a code: a keyed hash, so the cookie never holds the code itself.

    Parameters:
    code (str): The access code.

    Returns:
    str: Hex digest to store in the cookie.
    """
    return hmac.new(code.encode(), b"video-downloader-access", hashlib.sha256).hexdigest()


def is_this_mac(request):
    """
    True when the request comes from this Mac directly, not from another device or the tunnel.

    Parameters:
    request (flask.Request): The request.

    Returns:
    bool: Whether no code is needed.
    """
    try:
        loopback = ipaddress.ip_address(request.remote_addr or "").is_loopback
    except ValueError:
        return False
    return loopback and not any(h in request.headers for h in _PROXY_HEADERS)


def is_unlocked(request, code):
    """
    True when the request carries a valid unlock cookie.

    Parameters:
    request (flask.Request): The request.
    code (str): The access code.

    Returns:
    bool: Whether this device was let in.
    """
    given = request.cookies.get(COOKIE, "")
    return hmac.compare_digest(given.encode(), cookie_value(code).encode())


def code_matches(given, code):
    """
    Compares a typed code with the real one in constant time.

    Parameters:
    given (str/None): What the visitor sent.
    code (str): The access code.

    Returns:
    bool: Whether they match.
    """
    return hmac.compare_digest((given or "").strip().encode(), code.encode())


def client_key(request):
    """
    Who is guessing, for the wrong-code limit.

    A LAN device is known by its own address; any header it sends is ignored,
    so it can't pose as many visitors. Only tunnel traffic (from localhost) is
    told apart by cloudflared's Cf-Connecting-IP.

    Parameters:
    request (flask.Request): The request.

    Returns:
    str: The key.
    """
    addr = request.remote_addr or "?"
    try:
        if ipaddress.ip_address(addr).is_loopback:
            return "tunnel:" + request.headers.get("Cf-Connecting-IP", "?")
    except ValueError:
        pass
    return addr


def is_blocked(key):
    """True when this visitor made too many wrong guesses lately."""
    now = time.monotonic()
    with _lock:
        recent = [t for t in _failures.get(key, []) if now - t < WINDOW_SECONDS]
        _failures[key] = recent
        return len(recent) >= MAX_FAILURES


def record_failure(key):
    """Counts one wrong guess for this visitor."""
    with _lock:
        _failures.setdefault(key, []).append(time.monotonic())


def reset_attempts():
    """Forgets every wrong guess (for tests)."""
    with _lock:
        _failures.clear()


def safe_next(path):
    """
    A path on this app to return to after unlocking, or "/" for anything that could lead elsewhere.

    Parameters:
    path (str/None): The requested return path.

    Returns:
    str: A path starting with a single "/".
    """
    if not path or not path.startswith("/") or path.startswith(("//", "/\\")):
        return "/"
    return path


def without_code(path, args):
    """
    The same address without its code= part, so the code doesn't stay in the address bar.

    Parameters:
    path (str): The request path.
    args (werkzeug.datastructures.MultiDict): The query arguments.

    Returns:
    str: The path with the other arguments, e.g. a shared ?text=.
    """
    rest = [(k, v) for k, v in args.items(multi=True) if k != "code"]
    return path + ("?" + urlencode(rest) if rest else "")


def local_hostname():
    """
    This Mac's Bonjour name, e.g. "Tips-MacBook.local", which phones on the same Wi-Fi can open.

    Returns:
    str/None: The name, or None when it isn't a Mac or has none.
    """
    if sys.platform != "darwin":
        return None
    try:
        name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True,
                              timeout=2, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return f"{name}.local" if name else None


def lan_address():
    """
    This Mac's address on the Wi-Fi network, for the phone link.

    Returns:
    str/None: The address, or None when offline.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            # No packet is sent; this only picks the interface that would be used
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return None
