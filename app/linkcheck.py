"""Refuses links that would make this Mac fetch something on its own network.

Other devices (and, with --tunnel, anyone with the access code) can send this
app a link, and the app fetches it from this Mac. A link to 192.168.0.1 (the
router), localhost (this app and anything else on the Mac) or 169.254.169.254
would let them read pages they could never reach themselves (SSRF). Only
http(s) links to public addresses are allowed.

Known gap: a site could redirect to a private address after this check, or
change its DNS answer between the check and the download. That needs a
public site set up for it, and still only reveals what yt-dlp can parse.
"""

import ipaddress
import socket
from urllib.parse import urlsplit


class BlockedLink(ValueError):
    """A link this app refuses to fetch; the message is shown to the user."""


PRIVATE_MESSAGE = "Links to private or local addresses aren't allowed"


def _resolve(host):
    """
    Every address a name resolves to.

    Parameters:
    host (str): The host name.

    Returns:
    list: Address strings; empty when the name doesn't resolve.
    """
    try:
        return list({info[4][0] for info in socket.getaddrinfo(host, None)})
    except (socket.gaierror, UnicodeError, OSError):
        return []


def _as_address(host):
    """
    The host as an IP address, including old forms like "2130706433" or "0x7f.1" that mean 127.0.0.1.

    Parameters:
    host (str): The host from the link.

    Returns:
    ipaddress.IPv4Address/IPv6Address/None: The address, or None for a name.
    """
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        return ipaddress.ip_address(socket.inet_aton(host))
    except (OSError, ValueError):
        return None


def _is_public(address):
    """True for an address on the public internet (not this Mac, the LAN, link-local or reserved)."""
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


def check_public_link(url):
    """
    Raises BlockedLink unless url is an http(s) link to a public host.

    A name that doesn't resolve is let through: it can't reach anything, and
    the downloader then reports "couldn't reach the site" as usual.

    Parameters:
    url (str): The link the user sent.

    Raises:
    BlockedLink: For other schemes, missing hosts and private addresses.
    """
    parts = urlsplit((url or "").strip())
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise BlockedLink("Only http:// and https:// links can be downloaded")
    host = parts.hostname.rstrip(".")
    if host.lower() == "localhost" or host.lower().endswith(".localhost"):
        raise BlockedLink(PRIVATE_MESSAGE)
    literal = _as_address(host)
    addresses = [literal] if literal else [ipaddress.ip_address(a.split("%")[0]) for a in _resolve(host)]
    if any(not _is_public(a) for a in addresses):
        raise BlockedLink(PRIVATE_MESSAGE)
