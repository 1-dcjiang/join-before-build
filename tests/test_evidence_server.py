from __future__ import annotations

import http.client
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from server.app import EvidenceHTTPServer, EvidenceService, resolve_bind_config
from start import parse_args as parse_start_args


def _request_json(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    token: str = "",
) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        finally:
            exc.close()


class TestEvidenceHTTPServer(unittest.TestCase):
    def setUp(self):
        def fake_gh_search(query: str, *, limit: int = 6, cache=None):
            return [
                {
                    "repo": "acme/autoclip",
                    "url": "https://github.com/acme/autoclip",
                    "description": "video highlight clipper",
                    "stars": 1400,
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": "MIT",
                    "open_issues": 10,
                    "archived": False,
                    "topics": ["video"],
                }
            ], None

        def fake_gh_repo(repo: str, *, cache=None):
            return {
                "repo": repo,
                "url": f"https://github.com/{repo}",
                "description": "video highlight clipper",
                "stars": 1400,
                "pushed_at": "2026-12-20T00:00:00Z",
                "license": "MIT",
                "open_issues": 10,
                "prs_welcome": True,
                "has_contributing": True,
                "archived": False,
                "topics": ["video"],
            }, None

        def fake_npm(query: str, *, limit: int = 4, cache=None):
            return [], None

        self.svc = EvidenceService(
            gh_search=fake_gh_search,
            gh_repo=fake_gh_repo,
            gh_issues=lambda *a, **kw: ([], None),
            npm_search=fake_npm,
            crates_search=lambda *a, **kw: ([], None),
            pypi_lookup=lambda *a, **kw: (None, None),
            hn_search=lambda *a, **kw: ([], None),
        )
        self.httpd = EvidenceHTTPServer(("127.0.0.1", 0), self.svc)
        port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    def test_bind_security_defaults_and_lan_token_guard(self):
        host, port, token = resolve_bind_config(allow_lan=False, port=8787, token="")
        self.assertEqual((host, port, token), ("127.0.0.1", 8787, ""))
        with self.assertRaisesRegex(ValueError, "--allow-lan requires"):
            resolve_bind_config(allow_lan=True, port=8787, token="")
        host2, _, tok2 = resolve_bind_config(allow_lan=True, port=8787, token="secret-123")
        self.assertEqual((host2, tok2), ("0.0.0.0", "secret-123"))

    def test_all_five_api_endpoints_and_recheck(self):
        # 1. /api/discover
        status, disc = _request_json(
            self.base_url,
            "/api/discover",
            method="POST",
            body={"need": "video highlight clipper", "lang": "python", "limit": 6},
        )
        self.assertEqual(status, 200)
        self.assertTrue(disc["queries"])
        self.assertEqual(disc["candidates"][0]["repo"], "acme/autoclip")

        # 2. /api/score (code not audited yet -> gate is unavailable)
        status, scored = _request_json(
            self.base_url,
            "/api/score",
            method="POST",
            body={"repo": "acme/autoclip", "need": "video highlight clipper"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(scored["gate"], "unavailable")
        self.assertIn("activity", scored["evidence"])

        # 3. /api/verdict (unaudited candidate -> Unverified/run_audit; green audited -> Join)
        status, unverified_verd = _request_json(
            self.base_url,
            "/api/verdict",
            method="POST",
            body={"candidates": [scored["candidate"]], "need": "video highlight clipper"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(unverified_verd["verdict"], "Unverified")
        self.assertEqual(unverified_verd["next_action"]["kind"], "run_audit")

        green_candidate = {**scored["candidate"], "gate": "green"}
        status, verd = _request_json(
            self.base_url,
            "/api/verdict",
            method="POST",
            body={"candidates": [green_candidate], "need": "video highlight clipper"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(verd["verdict"], "Join")
        self.assertIn("next_action", verd)
        self.assertIn("RBB:VERDICT:JSON:BEGIN", verd["markdown"])

        # 4. /api/recheck
        status, recheck = _request_json(
            self.base_url,
            "/api/recheck",
            method="POST",
            body={"markdown": verd["markdown"]},
        )
        self.assertEqual(status, 200)
        self.assertFalse(recheck["stale"])

        # 5. /api/pack/{slug}
        status, pack = _request_json(self.base_url, "/api/pack/codex")
        self.assertEqual(status, 200)
        self.assertEqual(pack["entry"]["slug"], "codex")
        self.assertIn("RBB:INVARIANTS:BEGIN", pack["content"])

        # 6. /api/verify (good & tampered)
        status, ok_ver = _request_json(
            self.base_url,
            "/api/verify",
            method="POST",
            body={"slug": "codex", "text": pack["content"]},
        )
        self.assertEqual(status, 200)
        self.assertTrue(ok_ver["ok"])
        self.assertEqual(ok_ver["issues"], [])

        status, bad_ver = _request_json(
            self.base_url,
            "/api/verify",
            method="POST",
            body={"slug": "codex", "text": "tampered text without invariants"},
        )
        self.assertEqual(status, 200)
        self.assertFalse(bad_ver["ok"])
        self.assertIn("missing_invariants_block", bad_ver["issues"])

    def test_recheck_rate_limit_unavailable_and_archived_stale_and_verdict_warnings(self):
        # Verdict with empty candidates + warnings -> Unverified (never Build)
        status, warn_verd = _request_json(
            self.base_url,
            "/api/verdict",
            method="POST",
            body={
                "candidates": [],
                "need": "video highlight clipper",
                "warnings": ["round1:github(q): rate_limited(http 403)"],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(warn_verd["verdict"], "Unverified")
        self.assertEqual(warn_verd["next_action"]["kind"], "manual_checklist")

        _, scored = _request_json(
            self.base_url,
            "/api/score",
            method="POST",
            body={"repo": "acme/autoclip", "need": "video highlight clipper"},
        )
        _, verd = _request_json(
            self.base_url,
            "/api/verdict",
            method="POST",
            body={"candidates": [scored["candidate"]], "need": "video highlight clipper"},
        )

        # Rate-limited refresh -> status == "unavailable", stale == False
        limited_svc = EvidenceService(
            gh_repo=lambda repo, cache=None: (
                {
                    "repo": repo,
                    "stars": "unavailable",
                    "pushed_at": "unavailable",
                    "license": "unavailable",
                    "error": "rate_limited(http 403)",
                },
                "rate_limited(http 403)",
            )
        )
        limited_res = limited_svc.recheck({"markdown": verd["markdown"]})
        self.assertFalse(limited_res["stale"])
        self.assertEqual(limited_res["candidates"][0]["status"], "unavailable")

        # Archived flip -> status == "stale", reason includes "archived"
        archived_svc = EvidenceService(
            gh_repo=lambda repo, cache=None: (
                {
                    "repo": repo,
                    "stars": 1400,
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": "MIT",
                    "archived": True,
                },
                None,
            )
        )
        archived_res = archived_svc.recheck({"markdown": verd["markdown"]})
        self.assertTrue(archived_res["stale"])
        self.assertEqual(archived_res["candidates"][0]["status"], "stale")
        self.assertIn("archived", archived_res["candidates"][0]["reason"])

    def test_bearer_token_enforcement(self):
        secured = EvidenceHTTPServer(("127.0.0.1", 0), self.svc, auth_token="top-secret")
        url = f"http://127.0.0.1:{secured.server_address[1]}"
        t = threading.Thread(target=secured.serve_forever, daemon=True)
        t.start()
        try:
            code_no_auth, _ = _request_json(url, "/api/health")
            self.assertEqual(code_no_auth, 401)
            code_ok, data = _request_json(url, "/api/health", token="top-secret")
            self.assertEqual(code_ok, 200)
            self.assertTrue(data["ok"])
        finally:
            secured.shutdown()
            secured.server_close()
            t.join(timeout=5)

    def test_security_host_origin_content_type_and_unc_traversal(self):
        port = self.httpd.server_address[1]

        # 1. Host header DNS rebinding protection -> 403
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request("GET", "/api/health", headers={"Host": "evil.example"})
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.status, 403)
        finally:
            conn.close()

        # 2. Origin header CSRF protection on /api/* -> 403 on evil/null, 200 on localhost
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            for bad_origin in ("https://evil.example", "null"):
                conn.request("GET", "/api/health", headers={"Origin": bad_origin})
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 403)
            conn.request("GET", "/api/health", headers={"Origin": f"http://localhost:{port}"})
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.status, 200)
        finally:
            conn.close()

        # 3. POST /api/* requires application/json -> 415 on text/plain or missing Content-Type
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            conn.request(
                "POST",
                "/api/verify",
                body=json.dumps({"slug": "codex", "text": "x"}).encode("utf-8"),
                headers={"Content-Type": "text/plain"},
            )
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.status, 415)

            conn.request(
                "POST",
                "/api/verify",
                body=json.dumps({"slug": "codex", "text": "x"}).encode("utf-8"),
            )
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.status, 415)
        finally:
            conn.close()

        # 4. Windows SMB UNC & path traversal on static GET -> 400/403
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            for bad_path in ("/%5C%5Cevil%5Cshare", "/C:/Windows/win.ini", "/..%2FREADME.md"):
                conn.request("GET", bad_path)
                resp = conn.getresponse()
                resp.read()
                self.assertIn(resp.status, (400, 403), bad_path)
        finally:
            conn.close()

    def test_audit_endpoint_enforces_workspace_root_and_rejects_unc(self):
        ws = Path(tempfile.mkdtemp(prefix="rbb_ws_root_"))
        outside = Path(tempfile.mkdtemp(prefix="rbb_ws_outside_"))
        self.addCleanup(shutil.rmtree, ws, True)
        self.addCleanup(shutil.rmtree, outside, True)

        inside_repo = ws / "inside-repo"
        inside_repo.mkdir()
        (inside_repo / "app.py").write_text("def hello():\n    return 1\n", encoding="utf-8")

        scoped_svc = EvidenceService(workspace_root=ws)
        scoped_httpd = EvidenceHTTPServer(("127.0.0.1", 0), scoped_svc)
        scoped_url = f"http://127.0.0.1:{scoped_httpd.server_address[1]}"
        t = threading.Thread(target=scoped_httpd.serve_forever, daemon=True)
        t.start()
        try:
            st_ok, data_ok = _request_json(
                scoped_url,
                "/api/audit",
                method="POST",
                body={"path": str(inside_repo)},
            )
            self.assertEqual(st_ok, 200, data_ok)
            self.assertIn("local", data_ok)

            for bad_path in (
                str(outside),
                "\\\\evil\\share\\repo",
                "//evil/share/repo",
                "\\/evil\\share",
                "/\\evil/share",
                "D:foo",
            ):
                st_bad, data_bad = _request_json(
                    scoped_url,
                    "/api/audit",
                    method="POST",
                    body={"path": bad_path},
                )
                self.assertEqual(st_bad, 403, (bad_path, data_bad))
        finally:
            scoped_httpd.shutdown()
            scoped_httpd.server_close()
            t.join(timeout=5)

    def test_verdict_search_complete_false_blocks_build_and_browser_markdown_recheck(self):
        bad_cand = {
            "repo": "acme/unrelated",
            "url": "https://github.com/acme/unrelated",
            "stars": 1400,
            "pushed_at": "2026-12-20T00:00:00Z",
            "license": "MIT",
            "open_issues": 10,
            "prs_welcome": True,
            "scores": {
                "activity": 2,
                "responsiveness": 1,
                "license": 2,
                "contribution": 0,
                "fit": 0,
                "quality": 1,
            },
            "gate": "green",
            "evidence": {"fit": "matched 0/2 terms (none)"},
        }
        st_verd, verd = _request_json(
            self.base_url,
            "/api/verdict",
            method="POST",
            body={
                "candidates": [bad_cand],
                "need": "video clipper",
                "search_complete": False,
                "search_failed": False,
            },
        )
        self.assertEqual(st_verd, 200)
        self.assertEqual(verd["verdict"], "Unverified")

        browser_md = (
            "# Reuse-Before-Build Verdict\n\n"
            f"<!-- RBB:VERDICT:JSON {json.dumps(verd['record'], ensure_ascii=False)} -->\n"
        )
        st_recheck, recheck = _request_json(
            self.base_url,
            "/api/recheck",
            method="POST",
            body={"markdown": browser_md},
        )
        self.assertEqual(st_recheck, 200)
        self.assertFalse(recheck["stale"])

    def test_allowed_host_flag_and_lan_bound_socket_ip_allowed(self):
        lan_httpd = EvidenceHTTPServer(
            ("127.0.0.1", 0),
            self.svc,
            auth_token="lan-secret",
            allow_lan=True,
            allowed_hosts=["custom.lan.local:8787", "devbox.internal"],
        )
        port = lan_httpd.server_address[1]
        t = threading.Thread(target=lan_httpd.serve_forever, daemon=True)
        t.start()
        try:
            for host_hdr in (f"127.0.0.1:{port}", "custom.lan.local:9999", "devbox.internal"):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                try:
                    conn.request(
                        "GET",
                        "/api/health",
                        headers={"Host": host_hdr, "Authorization": "Bearer lan-secret"},
                    )
                    resp = conn.getresponse()
                    resp.read()
                    self.assertEqual(resp.status, 200, host_hdr)
                finally:
                    conn.close()

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                conn.request(
                    "GET",
                    "/api/health",
                    headers={"Host": "unlisted.example", "Authorization": "Bearer lan-secret"},
                )
                resp = conn.getresponse()
                resp.read()
                self.assertEqual(resp.status, 403)
            finally:
                conn.close()
        finally:
            lan_httpd.shutdown()
            lan_httpd.server_close()
            t.join(timeout=5)

        start_args = parse_start_args(
            ["--workspace", "C:\\ws", "--allowed-host", "a.local", "--allowed-host", "b.local"]
        )
        self.assertEqual(start_args.workspace, "C:\\ws")
        self.assertEqual(start_args.allowed_host, ["a.local", "b.local"])


if __name__ == "__main__":
    unittest.main()
