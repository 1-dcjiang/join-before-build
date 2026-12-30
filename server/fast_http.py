"""Fast keep-alive HTTPS JSON client for GitHub API (avoids per-request IPv6 localhost stall).

On hosts where a local proxy maps api.github.com to 127.0.0.1 while DNS also returns ::1,
Python's default socket.create_connection tries ::1 serially and stalls ~2s per new TCP
connection before falling back to IPv4. This client orders IPv4 first and reuses keep-alive
HTTPS connections per worker thread.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import ssl
import threading
from typing import Any

_TLS_CTX = ssl.create_default_context()
_LOCAL = threading.local()


def _ipv4_first_connection(host: str, port: int, timeout: float) -> http.client.HTTPSConnection:
    class _Conn(http.client.HTTPSConnection):
        def connect(self) -> None:
            infos = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
            infos.sort(key=lambda info: 0 if info[0] == socket.AF_INET else 1)
            last_err: OSError | None = None
            for fam, typ, proto, _cn, sa in infos:
                sock = socket.socket(fam, typ, proto)
                sock.settimeout(min(self.timeout or timeout, timeout))
                try:
                    sock.connect(sa)
                    self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                    return
                except OSError as exc:
                    last_err = exc
                    sock.close()
            raise last_err or OSError(f"cannot connect to {self.host}")

    return _Conn(host, port=port, timeout=timeout, context=_TLS_CTX)


def _pool() -> dict[tuple[str, int], http.client.HTTPSConnection]:
    conns = getattr(_LOCAL, "conns", None)
    if conns is None:
        conns = {}
        _LOCAL.conns = conns
    return conns


def get_json(url: str, *, timeout: float = 10.0) -> tuple[Any | None, str | None]:
    """GET a GitHub API HTTPS URL returning (json_or_None, err_or_None). Never logs tokens."""
    import urllib.parse

    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return None, "unsupported_url"
    host = parsed.hostname
    port = parsed.port or 443
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "reuse-before-build-mcp/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
        "Connection": "keep-alive",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    key = (host, port)
    conns = _pool()
    for attempt in range(2):
        conn = conns.get(key)
        if conn is None:
            conn = _ipv4_first_connection(host, port, timeout)
            conns[key] = conn
        try:
            conn.timeout = timeout
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            body = resp.read()
            if resp.status in (301, 302, 307, 308):
                loc = resp.getheader("Location") or ""
                if loc.startswith("https://api.github.com/") or loc.startswith("/"):
                    new_path = loc if loc.startswith("/") else loc.split("api.github.com", 1)[1]
                    conn.request("GET", new_path, headers=headers)
                    resp = conn.getresponse()
                    body = resp.read()
                else:
                    return None, f"http_{resp.status}"
            remaining = resp.getheader("X-RateLimit-Remaining")
            if resp.status == 403 or resp.status == 429:
                if remaining == "0":
                    return None, "rate_limited(http 403)"
                return None, f"http_{resp.status}"
            if resp.status != 200:
                if resp.status == 404:
                    return None, "http_404"
                return None, f"http_{resp.status}"
            try:
                return json.loads(body.decode("utf-8")), None
            except ValueError:
                return None, "invalid_json"
        except (http.client.HTTPException, OSError) as exc:
            try:
                conn.close()
            except Exception:
                pass
            conns.pop(key, None)
            if attempt == 1:
                return None, f"network_error({type(exc).__name__})"
    return None, "network_error(retry_exhausted)"
