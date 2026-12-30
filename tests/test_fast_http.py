from __future__ import annotations

import http.client
import json
import socket
import unittest
from unittest import mock

from server import fast_http


class _FakeResp:
    def __init__(self, status: int, body: bytes, headers: dict[str, str] | None = None):
        self.status = status
        self._body = body
        self._headers = {k.lower(): v for k, v in (headers or {}).items()}

    def read(self) -> bytes:
        return self._body

    def getheader(self, name: str) -> str | None:
        return self._headers.get(name.lower())


class _FakeConn:
    def __init__(self, steps: list):
        # Each step is either a _FakeResp or an exception instance to raise on getresponse.
        self.steps = list(steps)
        self.requests = 0
        self.timeout = 5.0
        self.closed = False

    def request(self, method, path, headers=None):
        self.requests += 1

    def getresponse(self):
        item = self.steps.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        self.closed = True


class TestFastHttp(unittest.TestCase):
    def setUp(self):
        # Clear thread-local pool between tests and pin direct connection path (no ambient proxy).
        fast_http._LOCAL.conns = {}
        p = mock.patch.object(fast_http, "_proxy_url_for", return_value=None)
        p.start()
        self.addCleanup(p.stop)

    def test_rejects_non_https(self):
        data, err = fast_http.get_json("http://api.github.com/repos/a/b")
        self.assertIsNone(data)
        self.assertEqual(err, "unsupported_url")

    def test_keepalive_reuse_and_error_codes(self):
        body = json.dumps({"ok": True}).encode()
        conn = _FakeConn([
            _FakeResp(200, body),
            _FakeResp(200, body),
            _FakeResp(404, b"{}"),
            _FakeResp(403, b"{}", {"X-RateLimit-Remaining": "0"}),
        ])
        with mock.patch.object(fast_http, "_ipv4_first_connection", return_value=conn) as factory:
            with mock.patch.dict("os.environ", {"GITHUB_TOKEN": ""}, clear=False):
                d1, e1 = fast_http.get_json("https://api.github.com/repos/a/b", timeout=5)
                d2, e2 = fast_http.get_json("https://api.github.com/repos/a/b", timeout=5)
                _d3, e3 = fast_http.get_json("https://api.github.com/repos/a/missing", timeout=5)
                _d4, e4 = fast_http.get_json("https://api.github.com/search/repositories?q=x", timeout=5)
        self.assertEqual((d1, e1), ({"ok": True}, None))
        self.assertEqual((d2, e2), ({"ok": True}, None))
        self.assertEqual(e3, "http_404")
        self.assertEqual(e4, "rate_limited(http 403)")
        factory.assert_called_once()
        self.assertEqual(conn.requests, 4)

    def test_stale_keepalive_reconnects_once(self):
        body = json.dumps({"fresh": 1}).encode()
        bad = _FakeConn([http.client.RemoteDisconnected("stale")])
        good = _FakeConn([_FakeResp(200, body)])
        with mock.patch.object(fast_http, "_ipv4_first_connection", side_effect=[bad, good]) as factory:
            with mock.patch.dict("os.environ", {"GITHUB_TOKEN": ""}, clear=False):
                data, err = fast_http.get_json("https://api.github.com/repos/a/b", timeout=5)
        self.assertEqual((data, err), ({"fresh": 1}, None))
        self.assertTrue(bad.closed)
        self.assertEqual(factory.call_count, 2)

    def test_ipv4_tried_before_ipv6_on_local_proxy(self):
        infos = [
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 443, 0, 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ]
        attempted: list[tuple] = []

        class FakeSock:
            def __init__(self, fam, typ, proto):
                self.fam = fam

            def settimeout(self, t):
                pass

            def connect(self, sa):
                attempted.append((self.fam, sa[0]))
                if self.fam == socket.AF_INET6:
                    raise OSError(10061, "refused")

            def close(self):
                pass

        with mock.patch("socket.getaddrinfo", return_value=infos), \
             mock.patch("socket.socket", side_effect=lambda f, t, p: FakeSock(f, t, p)), \
             mock.patch("ssl.SSLContext.wrap_socket", return_value=object()):
            conn = fast_http._ipv4_first_connection("api.github.com", 443, 5.0)
            conn.connect()
        self.assertEqual(attempted[0][0], socket.AF_INET, f"IPv4 should be tried first, got {attempted}")


if __name__ == "__main__":
    unittest.main()
