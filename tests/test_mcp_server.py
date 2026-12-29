from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mcp.server import SERVER_VERSION, RbbMcpServer
from server.app import EvidenceService

ROOT = Path(__file__).resolve().parents[1]


class TestMcpServer(unittest.TestCase):
    def setUp(self):
        def fake_gh_search(query: str, *, limit: int = 6, cache=None):
            return [
                {
                    "repo": "acme/autoclip",
                    "url": "https://github.com/acme/autoclip",
                    "description": "video highlight clipper",
                    "stars": 1200,
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": "MIT",
                    "open_issues": 8,
                    "archived": False,
                    "topics": ["video"],
                }
            ], None

        def fake_npm(query: str, *, limit: int = 4, cache=None):
            return [], None

        self.server = RbbMcpServer(
            EvidenceService(
                root=ROOT,
                gh_search=fake_gh_search,
                gh_issues=lambda *a, **kw: ([], None),
                npm_search=fake_npm,
                crates_search=lambda *a, **kw: ([], None),
                pypi_lookup=lambda *a, **kw: (None, None),
                hn_search=lambda *a, **kw: ([], None),
            )
        )

    def test_initialize_and_list_four_tools(self):
        init = self.server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert init is not None
        self.assertEqual(init["result"]["serverInfo"]["name"], "reuse-before-build")
        self.assertEqual(init["result"]["serverInfo"]["version"], SERVER_VERSION)
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        m = re.search(r"(?m)^version:\s*([^\s#]+)", skill_text)
        assert m is not None, "SKILL.md frontmatter missing version"
        self.assertEqual(SERVER_VERSION, m.group(1).strip("'\""))
        self.assertNotIn("-dev", SERVER_VERSION)

        notif = self.server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertIsNone(notif)

        listed = self.server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert listed is not None
        names = [t["name"] for t in listed["result"]["tools"]]
        self.assertEqual(
            names,
            [
                "rbb_candidates",
                "rbb_verdict",
                "rbb_pack",
                "rbb_check",
                "rbb_audit",
                "rbb_workshop_check",
                "rbb_workshop_sandbox",
                "rbb_workshop_pack",
            ],
        )

    def test_all_four_tools_via_jsonrpc(self):
        # 1. rbb_candidates
        cands_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": "rbb_candidates", "arguments": {"need": "video highlight clipper"}},
            }
        )
        assert cands_resp is not None
        self.assertFalse(cands_resp["result"]["isError"])
        cands_data = cands_resp["result"]["structuredContent"]
        self.assertEqual(cands_data["candidates"][0]["repo"], "acme/autoclip")

        # 2. rbb_verdict
        verdict_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "rbb_verdict",
                    "arguments": {
                        "candidates": cands_data["candidates"],
                        "need": "video highlight clipper",
                    },
                },
            }
        )
        assert verdict_resp is not None
        self.assertIn(
            verdict_resp["result"]["structuredContent"]["verdict"],
            {"Join", "Extend", "Fork", "Build", "Unverified"},
        )

        # 3. rbb_pack
        pack_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {"name": "rbb_pack", "arguments": {"host": "cursor"}},
            }
        )
        assert pack_resp is not None
        pack = pack_resp["result"]["structuredContent"]
        self.assertEqual(pack["target"], ".cursor/rules/reuse-before-build.mdc")
        self.assertIn("RBB:INVARIANTS:BEGIN", pack["content"])

        # 4. rbb_check
        check_resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {"name": "rbb_check", "arguments": {"host": "cursor", "text": pack["content"]}},
            }
        )
        assert check_resp is not None
        self.assertTrue(check_resp["result"]["structuredContent"]["ok"])

    def test_stdio_subprocess_roundtrip(self):
        requests = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "rbb_pack", "arguments": {"host": "codex"}},
                    }
                ),
            ]
        ) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "mcp.server"],
            cwd=str(ROOT),
            input=requests,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["id"], 1)
        self.assertEqual(len(lines[1]["result"]["tools"]), 8)
        self.assertEqual(lines[2]["result"]["structuredContent"]["target"], "AGENTS.md")

    def test_rbb_audit_rejects_path_outside_workspace(self):
        outside = str(Path(tempfile.gettempdir()) / "outside-repo")
        for bad in (
            outside,
            "\\\\evil\\share\\repo",
            "//evil/share/repo",
            "\\/evil\\share",
            "/\\evil/share",
            "D:foo",
            "bad\x00path",
        ):
            for tool_name in ("rbb_audit", "rbb_workshop_check"):
                resp = self.server.handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 21,
                        "method": "tools/call",
                        "params": {"name": tool_name, "arguments": {"path": bad}},
                    }
                )
                assert resp is not None
                self.assertTrue(resp["result"]["isError"], (tool_name, bad))

    def test_rbb_verdict_search_complete_false_blocks_build(self):
        bad_cand = {
            "repo": "acme/unrelated",
            "url": "https://github.com/acme/unrelated",
            "stars": 100,
            "pushed_at": "2026-12-20T00:00:00Z",
            "license": "MIT",
            "open_issues": 1,
            "prs_welcome": False,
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
        resp = self.server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 22,
                "method": "tools/call",
                "params": {
                    "name": "rbb_verdict",
                    "arguments": {
                        "candidates": [bad_cand],
                        "need": "video clipper",
                        "search_complete": False,
                        "search_failed": False,
                    },
                },
            }
        )
        assert resp is not None
        self.assertFalse(resp["result"]["isError"])
        self.assertEqual(resp["result"]["structuredContent"]["verdict"], "Unverified")

    def test_workspace_flag_and_rbb_workspace_env_var(self):
        ws = Path(tempfile.mkdtemp(prefix="rbb_mcp_ws_"))
        self.addCleanup(shutil.rmtree, ws, True)
        repo_dir = ws / "demo-repo"
        repo_dir.mkdir()
        (repo_dir / "main.py").write_text("def f():\n    return 1\n", encoding="utf-8")

        requests = "\n".join(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "rbb_audit", "arguments": {"path": str(repo_dir)}},
                    }
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": "rbb_audit", "arguments": {"path": str(ROOT)}},
                    }
                ),
            ]
        ) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "mcp.server", "--workspace", str(ws)],
            cwd=str(ROOT),
            input=requests,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 2)
        self.assertFalse(lines[0]["result"]["isError"], lines[0])
        self.assertTrue(lines[1]["result"]["isError"], lines[1])

        old_ws = os.environ.get("RBB_WORKSPACE")
        os.environ["RBB_WORKSPACE"] = str(ws)
        try:
            env_srv = RbbMcpServer(EvidenceService(root=ROOT))
            self.assertEqual(env_srv.service.workspace_root, ws.resolve())
        finally:
            if old_ws is None:
                os.environ.pop("RBB_WORKSPACE", None)
            else:
                os.environ["RBB_WORKSPACE"] = old_ws

    def test_offline_and_partial_rbb_candidates_to_rbb_verdict_never_build(self):
        offline_srv = RbbMcpServer(
            EvidenceService(
                root=ROOT,
                gh_search=lambda q, **kw: ([], "network_error(URLError)"),
                gh_issues=lambda q, **kw: ([], "network_error(URLError)"),
                npm_search=lambda q, **kw: ([], "network_error(URLError)"),
                crates_search=lambda q, **kw: ([], "network_error(URLError)"),
                pypi_lookup=lambda n, **kw: (None, "network_error(URLError)"),
                hn_search=lambda q, **kw: ([], "network_error(URLError)"),
            )
        )
        cands_resp = offline_srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 30,
                "method": "tools/call",
                "params": {"name": "rbb_candidates", "arguments": {"need": "unique internal sync tool"}},
            }
        )
        assert cands_resp is not None
        cands_payload = cands_resp["result"]["structuredContent"]
        self.assertFalse(cands_payload["search_complete"])
        self.assertTrue(cands_payload["search_failed"])
        self.assertEqual(cands_payload["candidates"], [])

        verd_resp = offline_srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 31,
                "method": "tools/call",
                "params": {
                    "name": "rbb_verdict",
                    "arguments": {
                        "need": "unique internal sync tool",
                        "candidates": cands_payload["candidates"],
                        "queries": cands_payload["queries"],
                        "search_complete": cands_payload["search_complete"],
                        "search_failed": cands_payload["search_failed"],
                        "warnings": cands_payload["warnings"],
                    },
                },
            }
        )
        assert verd_resp is not None
        self.assertEqual(verd_resp["result"]["structuredContent"]["verdict"], "Unverified")

        # Partial failure with non-empty mismatched candidate -> still Unverified, NEVER Build.
        calls = {"n": 0}

        def partial_gh_search(query: str, *, limit: int = 6, cache=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return [
                    {
                        "repo": "acme/unrelated",
                        "url": "https://github.com/acme/unrelated",
                        "description": "unrelated library",
                        "stars": 100,
                        "pushed_at": "2026-12-20T00:00:00Z",
                        "license": "MIT",
                        "open_issues": 1,
                        "archived": False,
                        "topics": [],
                    }
                ], None
            return [], "rate_limited(http 403)"

        partial_srv = RbbMcpServer(
            EvidenceService(
                root=ROOT,
                gh_search=partial_gh_search,
                gh_issues=lambda *a, **kw: ([], None),
                npm_search=lambda *a, **kw: ([], None),
                crates_search=lambda *a, **kw: ([], None),
                pypi_lookup=lambda *a, **kw: (None, None),
                hn_search=lambda *a, **kw: ([], None),
            )
        )
        p_cands = partial_srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 32,
                "method": "tools/call",
                "params": {"name": "rbb_candidates", "arguments": {"need": "custom telemetry router"}},
            }
        )
        assert p_cands is not None
        p_payload = p_cands["result"]["structuredContent"]
        self.assertFalse(p_payload["search_complete"])
        self.assertTrue(p_payload["search_failed"])
        p_verd = partial_srv.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 33,
                "method": "tools/call",
                "params": {
                    "name": "rbb_verdict",
                    "arguments": {
                        "need": "custom telemetry router",
                        "candidates": p_payload["candidates"],
                        "queries": p_payload["queries"],
                        "search_complete": p_payload["search_complete"],
                        "search_failed": p_payload["search_failed"],
                        "warnings": p_payload["warnings"],
                    },
                },
            }
        )
        assert p_verd is not None
        self.assertEqual(p_verd["result"]["structuredContent"]["verdict"], "Unverified")

    def test_unexpected_exception_returns_jsonrpc_internal_error_without_crash(self):
        def boom(*args, **kwargs):
            raise RuntimeError("unexpected boom")

        broken_srv = RbbMcpServer(EvidenceService(root=ROOT, gh_search=boom))
        inp = io.StringIO(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 42,
                    "method": "tools/call",
                    "params": {"name": "rbb_candidates", "arguments": {"need": "anything"}},
                }
            )
            + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 43, "method": "ping"})
            + "\n"
        )
        out = io.StringIO()
        rc = broken_srv.serve_stdio(stdin=inp, stdout=out)
        self.assertEqual(rc, 0)
        responses = [json.loads(ln) for ln in out.getvalue().splitlines() if ln.strip()]
        self.assertEqual(len(responses), 2)
        self.assertEqual(responses[0]["id"], 42)
        self.assertEqual(responses[0]["error"]["code"], -32603)
        self.assertIn("unexpected boom", responses[0]["error"]["message"])
        self.assertEqual(responses[1], {"jsonrpc": "2.0", "id": 43, "result": {}})


if __name__ == "__main__":
    unittest.main()
