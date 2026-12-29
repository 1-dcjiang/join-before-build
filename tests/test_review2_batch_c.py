"""Batch C (review v1.3.4): M6 verdict fail-closed, M7 artifact contracts, M8 backend hygiene, quick lane & Pages gating."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from compiler.canonical import ROOT, load_canonical
from compiler.compile import compile_all, compile_host
from mcp.server import RbbMcpServer
from server import audit as audit_mod
from server.app import EvidenceHTTPServer, EvidenceService
from server.providers.github import search_repositories
from server.research import run_three_round_research
from server.scoring import decide_verdict, score_candidate
from workshop.checker import SKIP_DIRS as CHECKER_SKIP
from workshop.packager import SKIP_DIRS as PACKAGER_SKIP
from workshop.packager import compile_generic_skill

WEB = ROOT / "web"


def _candidate_mismatch_fit0() -> dict:
    return score_candidate(
        {
            "repo": "acme/unrelated",
            "description": "totally unrelated thing",
            "pushed_at": "2026-12-20T00:00:00Z",
            "stars": 10,
            "license": "MIT",
            "open_issues": 1,
            "archived": False,
        },
        need="pomodoro timer",
    )


class TestReview2McpAndVerdict(unittest.TestCase):
    def _service(self, npm_hits: list | None = None) -> EvidenceService:
        def fake_gh_search(query, *, limit=6, cache=None):
            return [
                {
                    "repo": "acme/pomodoro",
                    "url": "https://github.com/acme/pomodoro",
                    "description": "pomodoro timer",
                    "stars": 50,
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": "MIT",
                    "open_issues": 2,
                    "archived": False,
                }
            ], None

        return EvidenceService(
            root=ROOT,
            gh_search=fake_gh_search,
            gh_issues=lambda *a, **kw: ([], None),
            npm_search=lambda q, *, limit=4, cache=None: (list(npm_hits or []), None),
            crates_search=lambda *a, **kw: ([], None),
            pypi_lookup=lambda *a, **kw: (None, None),
            hn_search=lambda *a, **kw: ([], None),
        )

    def test_discover_returns_ecosystem_flag_and_verdict_derives_it(self):
        svc = self._service(npm_hits=[{"name": "pomodoro-pkg", "version": "1.0.0"}])
        disc = svc.discover("pomodoro timer")
        self.assertIn("has_ecosystem_hits", disc)
        self.assertTrue(disc["has_ecosystem_hits"])

        # Even if the caller forwards ONLY candidates from rbb_candidates, verdict derives ecosystem hits.
        cands = disc["candidates"]
        self.assertTrue(cands and all(c.get("has_ecosystem_hits") is True for c in cands))
        out = svc.verdict(cands, need="pomodoro timer", search_complete=True)
        self.assertEqual(out["verdict"], "Unverified")

        # Explicit false from clean Round 2 still works and MCP path handles omitted flag safely.
        clean_svc = self._service(npm_hits=[])
        clean_disc = clean_svc.discover("pomodoro timer")
        self.assertFalse(clean_disc["has_ecosystem_hits"])
        mcp = RbbMcpServer(clean_svc)
        # Use fit=0 candidate to isolate Build vs Unverified logic on MCP tool call.
        fit0 = _candidate_mismatch_fit0()
        call_body = {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "rbb_verdict", "arguments": {"candidates": [fit0], "need": "pomodoro timer"}},
        }
        resp = mcp.handle_request(call_body)
        payload = json.loads(resp["result"]["content"][0]["text"])
        # search_complete omitted -> must fail closed, never Build.
        self.assertEqual(payload["verdict"], "Unverified")

        # With explicit search_complete=True and fit=0 + MIT, Build is allowed when truly complete & no eco hits.
        call_body["params"]["arguments"].update({"search_complete": True, "has_ecosystem_hits": False})
        resp2 = mcp.handle_request(call_body)
        payload2 = json.loads(resp2["result"]["content"][0]["text"])
        self.assertEqual(payload2["verdict"], "Build")

        # Candidate with has_ecosystem_hits=True forwarded to MCP without flag also blocks Build.
        fit0_eco = dict(fit0, has_ecosystem_hits=True)
        call_body["params"]["arguments"] = {"candidates": [fit0_eco], "need": "pomodoro timer", "search_complete": True}
        resp3 = mcp.handle_request(call_body)
        payload3 = json.loads(resp3["result"]["content"][0]["text"])
        self.assertEqual(payload3["verdict"], "Unverified")

    def test_research_marks_incomplete_search_on_github_incomplete_results(self):
        def incomplete_search(q, *, limit=6, cache=None):
            return [{"repo": "acme/x", "description": "pomodoro", "license": "MIT"}], "incomplete_results"

        res = run_three_round_research(
            "pomodoro timer",
            gh_search=incomplete_search,
            gh_issues=lambda *a, **kw: ([], None),
            npm_search=lambda *a, **kw: ([], None),
            crates_search=lambda *a, **kw: ([], None),
            pypi_lookup=lambda *a, **kw: (None, None),
            hn_search=lambda *a, **kw: ([], None),
        )
        self.assertFalse(res["search_complete"])
        self.assertTrue(res["search_failed"])
        dec = decide_verdict([_candidate_mismatch_fit0()], need="pomodoro timer", search_complete=res["search_complete"], search_failed=res["search_failed"])
        self.assertEqual(dec["verdict"], "Unverified")


class TestReview2BackendHygiene(unittest.TestCase):
    def test_search_repositories_incomplete_results_not_cached(self):
        calls = []

        class FakeCache:
            def get(self, ns, key):
                return None

            def set(self, ns, key, value):
                calls.append((ns, key))

        payload = {
            "incomplete_results": True,
            "items": [
                {
                    "full_name": "acme/pomodoro",
                    "html_url": "https://github.com/acme/pomodoro",
                    "description": "timer",
                    "stargazers_count": 10,
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": {"spdx_id": "MIT"},
                    "open_issues_count": 1,
                    "archived": False,
                }
            ],
        }
        items, err = search_repositories("pomodoro", fetcher=lambda u: (payload, None), cache=FakeCache())
        self.assertEqual(err, "incomplete_results")
        self.assertEqual(len(items), 1)
        self.assertEqual(calls, [], "incomplete search results must not be cached as complete")

        payload["incomplete_results"] = False
        items2, err2 = search_repositories("pomodoro", fetcher=lambda u: (payload, None), cache=FakeCache())
        self.assertIsNone(err2)
        self.assertEqual(len(items2), 1)
        self.assertEqual(len(calls), 1)

    def test_audit_syntax_oversize_and_file_cap_never_silent_green(self):
        def make_clean_repo(base: Path) -> Path:
            r = base / "repo"
            r.mkdir(parents=True)
            (r / "core.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            (r / "tests").mkdir()
            (r / "tests" / "test_core.py").write_text(
                "from core import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8"
            )
            return r

        # Baseline clean repo has no syntax/size/cap signals.
        with tempfile.TemporaryDirectory(prefix="rbb_audit_clean_") as tmp:
            r = make_clean_repo(Path(tmp))
            base_rep = audit_mod.audit_local_repo(r)
            checks = {s["check"] for s in base_rep["signals"]}
            self.assertNotIn("python_syntax_error", checks)
            self.assertNotIn("file_size_limit_exceeded", checks)

            (r / "broken.py").write_text("def broken(:\n    pass\n", encoding="utf-8")
            syn_rep = audit_mod.audit_local_repo(r)
            self.assertNotEqual(syn_rep["gate"], "green")
            self.assertIn("python_syntax_error", {s["check"] for s in syn_rep["signals"]})

        with tempfile.TemporaryDirectory(prefix="rbb_audit_cap_") as tmp:
            r = make_clean_repo(Path(tmp))
            for i in range(6):
                (r / f"mod_{i}.py").write_text(f"VALUE = {i}\n", encoding="utf-8")
            with mock.patch.object(audit_mod, "MAX_SCAN_FILES", 2):
                rep = audit_mod.audit_local_repo(r)
            self.assertNotEqual(rep["gate"], "green")
            self.assertIn("scan_file_limit_exceeded", {s["check"] for s in rep["signals"]})

        with tempfile.TemporaryDirectory(prefix="rbb_audit_size_") as tmp:
            r = make_clean_repo(Path(tmp))
            (r / "large_clean.py").write_text("# padding line for size check\n" * 20, encoding="utf-8")
            with mock.patch.object(audit_mod, "MAX_FILE_BYTES", 200):
                rep = audit_mod.audit_local_repo(r)
            self.assertNotEqual(rep["gate"], "green")
            self.assertIn("file_size_limit_exceeded", {s["check"] for s in rep["signals"]})

    def test_packager_and_checker_tests_dir_policy_aligned(self):
        self.assertIn("tests", CHECKER_SKIP)
        self.assertIn("tests", PACKAGER_SKIP)
        with tempfile.TemporaryDirectory(prefix="rbb_pack_tests_") as tmp:
            sdir = Path(tmp)
            (sdir / "SKILL.md").write_text("---\nname: clean-skill\ndescription: clean demo skill\n---\n\n# clean-skill\n", encoding="utf-8")
            (sdir / "references").mkdir()
            (sdir / "references" / "guide.md").write_text("GUIDE_BODY_OK\n", encoding="utf-8")
            (sdir / "tests").mkdir()
            (sdir / "tests" / "test_fixture.py").write_text('API_KEY = "sk-fakesyntheticfixture1234567890"\n', encoding="utf-8")
            compiled = compile_generic_skill(sdir, hosts=["claude-code"])
            keys = [k for k in compiled["files"] if k.endswith("/SKILL.md") or "/" in k]
            self.assertFalse(any("/tests/" in k or k.endswith("tests/test_fixture.py") for k in keys), keys)
            self.assertTrue(any("references/guide.md" in k for k in keys))

    def test_recheck_bypasses_cache_and_static_pages_served_without_token(self):
        svc = EvidenceService(root=ROOT)
        meta = {
            "repo": "acme/x",
            "pushed_at": "2026-12-25T00:00:00Z",
            "stars": 10,
            "license": "MIT",
            "archived": False,
            "open_issues": 1,
        }
        calls = []

        def spy_gh_repo(repo, *, cache=None):
            calls.append(cache)
            return meta, None

        svc._gh_repo = spy_gh_repo
        with mock.patch("server.app.check_verdict_staleness", return_value={"stale": False}):
            svc.recheck({"record": {"verdict": "Unverified", "candidates": [{"repo": "acme/x"}]}})
        self.assertEqual(calls, [None], "recheck must fetch fresh metadata (cache=None) instead of 30-min cache")

        secured = EvidenceHTTPServer(("127.0.0.1", 0), svc, auth_token="top-secret")
        t = threading.Thread(target=secured.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{secured.server_address[1]}"

        def get_status(path, token=""):
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            req = urllib.request.Request(base + path, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310
                    body = r.read().decode("utf-8", errors="replace")
                    return r.status, body
            except urllib.error.HTTPError as exc:
                try:
                    return exc.code, exc.read().decode("utf-8", errors="replace")
                finally:
                    exc.close()

        try:
            st_root, body_root = get_status("/")
            self.assertEqual(st_root, 200)
            self.assertIn("<html", body_root.lower())
            st_ws, _ = get_status("/workshop.html")
            self.assertEqual(st_ws, 200)
            st_api, _ = get_status("/api/health")
            self.assertEqual(st_api, 401)
            st_api_ok, _ = get_status("/api/health", token="top-secret")
            self.assertEqual(st_api_ok, 200)
        finally:
            secured.shutdown()


class TestReview2ArtifactsAndWorkflow(unittest.TestCase):
    def test_dify_raycast_and_python_agent_reasoning_content(self):
        # Dify showcase retrieval_mode present and valid enum
        script = r"""
const fs = require('fs'); const vm = require('vm');
const ctx = {}; ctx.window = ctx; ctx.globalThis = ctx;
for (const f of ['wb-skill.js', 'wb-plugin.js', 'wb-workflow.js', 'workshop-showcases.js']) {
  vm.runInNewContext(fs.readFileSync('WEBASSETS/' + f, 'utf8'), ctx);
}
const wf = ctx.RBBWorkflowWorkbench.scaffold({ name: 'reason-agent', goal: 'demo', archetype: 'python-agent' });
const ray = ctx.RBBPluginWorkbench.scaffold({ name: 'ray-demo', goal: 'demo', archetype: 'raycast-extension' });
const dify = ctx.RBBWorkshopShowcases.workflow.find(p => p.name === 'dify-support-rag' || (p.label && p.label.includes('Dify'))) || ctx.RBBWorkshopShowcases.workflow[0];
process.stdout.write(JSON.stringify({ wfFiles: wf.files, rayReadme: ray.files['README.md'], difyYaml: dify.files['workflow.yml'] }));
""".replace("WEBASSETS", str(WEB / "assets").replace("\\", "/"))
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout)

        self.assertIn('retrieval_mode: "single"', res["difyYaml"])
        self.assertIn("assets/command-icon.png", res["rayReadme"])
        self.assertNotIn("扩展根目录下的 `command-icon.png`", res["rayReadme"])

        # Write generated Python agent files and run its real offline unittest suite.
        with tempfile.TemporaryDirectory(prefix="rbb_agent_reason_") as tmp:
            t = Path(tmp)
            for rel, content in res["wfFiles"].items():
                dest = t / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8", newline="\n")
            run = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                cwd=str(t), capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
            self.assertIn("Ran 3 tests", run.stderr)

    def test_quick_lane_budget_and_pages_gating_and_online_copy(self):
        comp = compile_all(ROOT)
        self.assertEqual(comp.failures, [])
        src = load_canonical(ROOT)
        chatgpt = next(h for h in src.registry["hosts"] if h["slug"] == "chatgpt")
        ch = compile_host(chatgpt, src)
        zh_text = ch.files[ch.entry["path"].removeprefix("dist/")].decode("utf-8")
        self.assertIn("一次性脚本", zh_text)
        self.assertIn("需长期维护且命中升级", zh_text)
        en_quick = comp.files["claude-ai/chat_prompt.en.md"].decode("utf-8")
        self.assertIn("trigger: one-off scripts/single-file tools", en_quick)

        ev_html = (WEB / "evidence.html").read_text(encoding="utf-8")
        ws_html = (WEB / "workshop.html").read_text(encoding="utf-8")
        self.assertIn("在线版说明", ev_html)
        self.assertIn("核对清单", ev_html)
        self.assertIn("在线版只给候选和核对清单", ws_html)


if __name__ == "__main__":
    unittest.main()
