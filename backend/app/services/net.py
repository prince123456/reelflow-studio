"""Shared HTTP helpers. Tests swap `transport` for an httpx.MockTransport."""
import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .. import config

transport: httpx.BaseTransport | None = None


def check_url(url: str) -> None:
    """On a public server, refuse addresses inside its own network."""
    if not config.BLOCK_PRIVATE_URLS:
        return
    host = urlparse(url).hostname or ""
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except OSError:
        raise ValueError("that address could not be found") from None
    if not found or not all(ipaddress.ip_address(ip.split("%")[0]).is_global for ip in found):
        raise ValueError("that address is not reachable from this server; use a public one")


def client(timeout: float = 60) -> httpx.Client:
    # The hook also runs for each redirect.
    return httpx.Client(timeout=timeout, transport=transport, follow_redirects=True,
                        event_hooks={"request": [lambda request: check_url(str(request.url))]})


def check(response: httpx.Response, what: str) -> dict:
    """Return JSON or raise a readable error (never includes request headers or keys)."""
    if response.status_code >= 400:
        raise RuntimeError(f"{what} failed (HTTP {response.status_code}): {response.text[:500]}")
    try:
        return response.json()
    except ValueError:
        raise RuntimeError(f"{what} returned a non-JSON response") from None


def download(url: str, dest: Path, params: dict | None = None) -> Path:
    with client(300) as c, c.stream("GET", url, params=params) as r:
        if r.status_code >= 400:
            raise RuntimeError(f"Download failed (HTTP {r.status_code})")
        with dest.open("wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
    return dest
