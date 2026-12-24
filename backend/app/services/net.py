"""Shared HTTP helpers. Tests swap `transport` for an httpx.MockTransport."""
from pathlib import Path

import httpx

transport: httpx.BaseTransport | None = None


def client(timeout: float = 60) -> httpx.Client:
    return httpx.Client(timeout=timeout, transport=transport, follow_redirects=True)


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
