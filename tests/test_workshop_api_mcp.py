from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from mcp.server import RbbMcpServer
from server.app import EvidenceHTTPServer, EvidenceService


def _http_json(base_url: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
        return resp.status, json.loads(resp.read().decode("utf-8"))


class TestWorkshopApiAndMcp(unittest.TestCase):
    def setUp(self):
        self.svc = EvidenceService()
        self.httpd = EvidenceHTTPServer(("127.0.0.1", 0), self.svc)
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    def test_workshop_http_endpoints_end_to_end(self):
        st, tpls = _http_json(self.base_url, "/api/workshop/templates")
        self.assertEqual(st, 200)
        self.assertEqual(len(tpls["templates"]), 4)

        st, scaf = _http_json(
            self.base_url,
            "/api/workshop/scaffold",
            {"name": "Daily Standup Helper", "goal": "Summarize git commits into a standup note", "template": "gpt-instruction"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(scaf["slug"], "daily-standup-helper")
        skill_md = scaf["files"]["SKILL.md"]

        st, chk = _http_json(
            self.base_url,
            "/api/workshop/check",
            {"skill_md": skill_md, "strict": True},
        )
        self.assertEqual(st, 200)
        self.assertTrue(chk["ok"], chk)

        st, sbx = _http_json(
            self.base_url,
            "/api/workshop/sandbox",
            {"skill_md": skill_md, "strict": True, "hosts": ["deepseek-harness", "chatgpt", "cursor"]},
        )
        self.assertEqual(st, 200)
        self.assertTrue(sbx["ok"], sbx)
        self.assertEqual(len(sbx["steps"]), 7)

        st, packed = _http_json(
            self.base_url,
            "/api/workshop/pack",
            {"skill_md": skill_md, "hosts": ["deepseek-harness", "chatgpt", "cursor"]},
        )
        self.assertEqual(st, 200)
        self.assertEqual(packed["manifest"]["host_count"], 3)
        self.assertIn("deepseek-harness/daily-standup-helper/SKILL.md", packed["files"])
        self.assertIn("chatgpt/chat_prompt.md", packed["files"])

    def test_workshop_mcp_tools(self):
        mcp_srv = RbbMcpServer(self.svc)
        scaf = self.svc.workshop_scaffold(
            name="Release Notes Bot",
            goal="Draft release notes from merged PR titles",
            template="workflow-skill",
        )
        skill_md = scaf["files"]["SKILL.md"]

        for tool, args in (
            ("rbb_workshop_check", {"skill_md": skill_md, "strict": True}),
            ("rbb_workshop_sandbox", {"skill_md": skill_md, "hosts": ["deepseek-harness", "chatgpt"]}),
            ("rbb_workshop_pack", {"skill_md": skill_md, "hosts": ["deepseek-harness", "chatgpt"]}),
        ):
            resp = mcp_srv.handle_request(
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}
            )
            assert resp is not None
            self.assertFalse(resp["result"]["isError"], resp)

    def test_http_workshop_rejects_path_parameter(self):
        outside = tempfile.gettempdir()
        for endpoint in ("/api/workshop/check", "/api/workshop/sandbox", "/api/workshop/pack"):
            req = urllib.request.Request(
                f"{self.base_url}{endpoint}",
                data=json.dumps({"path": outside}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=10)  # noqa: S310
            try:
                self.assertEqual(ctx.exception.code, 400)
                payload = json.loads(ctx.exception.read().decode("utf-8"))
                self.assertIn("filesystem path is disabled", payload["error"])
            finally:
                ctx.exception.close()

    def test_mcp_workshop_rejects_path_outside_workspace_root(self):
        mcp_srv = RbbMcpServer(self.svc)
        outside_path = str(Path(tempfile.gettempdir()) / "outside-skill")
        for tool in ("rbb_workshop_check", "rbb_workshop_sandbox", "rbb_workshop_pack"):
            resp = mcp_srv.handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {"name": tool, "arguments": {"path": outside_path}},
                }
            )
            assert resp is not None
            self.assertTrue(resp["result"]["isError"], resp)
            err = json.loads(resp["result"]["content"][0]["text"])
            self.assertIn("path must stay within workspace root", err["error"])

    def test_inline_skill_without_name_packs_with_kebab_case_temp_dir(self):
        unnamed_skill = "---\ndescription: Unnamed inline skill\n---\n\n# Inline\n"
        st, packed = _http_json(
            self.base_url,
            "/api/workshop/pack",
            {"skill_md": unnamed_skill, "hosts": ["chatgpt"]},
        )
        self.assertEqual(st, 200, packed)
        self.assertTrue(packed["manifest"]["skill"].startswith("rbb-ws-api-"))


if __name__ == "__main__":
    unittest.main()
