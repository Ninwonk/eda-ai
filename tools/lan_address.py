"""Turning a bind address into a URL someone else can actually open.

A demo bound to ``0.0.0.0`` prints ``http://0.0.0.0:51080`` unless something
rewrites it, and that URL works on no machine at all — including the one that
printed it. These helpers resolve the host's LAN address so the banner shows
the link a colleague can paste into a browser or an MCP client config.
"""

from __future__ import annotations

import os
import socket


WILDCARD_HOSTS = frozenset({"0.0.0.0", "::", "[::]", ""})


def is_wildcard(host: str) -> bool:
    """Whether ``host`` means "every interface" rather than a specific one."""
    return host.strip() in WILDCARD_HOSTS


def local_ipv4() -> str | None:
    """Best guess at this machine's LAN IPv4 address.

    Opens a UDP socket towards a routable address to ask the OS which local
    interface it would use. No packet is sent, so this works offline and does
    not depend on the destination existing.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.2)
            sock.connect(("10.255.255.255", 1))
            address = sock.getsockname()[0]
    except OSError:
        return None
    return address if address and not address.startswith("127.") else None


def reachable_host(bind_host: str) -> str:
    """The host part of a URL that reaches a service bound to ``bind_host``.

    ``EDA_PUBLIC_HOST`` wins for wildcard binds: inside a container the detected
    address is the container's own, which nobody outside can open.
    """
    if not is_wildcard(bind_host):
        return bind_host
    public_host = os.environ.get("EDA_PUBLIC_HOST", "").strip()
    if public_host:
        return public_host
    return local_ipv4() or "127.0.0.1"


def describe_binding(bind_host: str, port: int, *, scheme: str = "http", path: str = "") -> str:
    """Render a URL for ``bind_host:port``, noting when it is LAN-visible."""
    host = reachable_host(bind_host)
    url = f"{scheme}://{host}:{port}{path}"
    if is_wildcard(bind_host):
        return f"{url}  (also http://127.0.0.1:{port}{path} on this machine)"
    return url
