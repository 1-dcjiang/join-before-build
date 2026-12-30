"""Regression tests for review A3646 items 1-7 (MCP retrieval, HTTP proxy, D-9 metrics)."""

from __future__ import annotations

import base64
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from mcp.server import RbbMcpServer
from scripts import ab_eval
from server import fast_http
from server.app import EvidenceService
from server.cache import DiskCache
from server.retrieval import (
    extract_agent_terms,
    fetch_readme_text,
    rerank_with_readmes,
    run_agent_discovery,
)


class TestRepoRecognitionAndD9Rescore(unittest.TestCase):
    def test_owner_digit_start_allowed_but_pure_numeric_ratio_rejected(self):
        repos = ab_eval.extract_repo_candidates("推荐 1samyak/jsonl-log-summary 和 https://github.com/1-dcjiang/reuse-before-build")
        self.assertIn("1samyak/jsonl-log-summary", [r.lower() for r in repos])
        self.assertIn("1-dcjiang/reuse-before-build", [r.lower() for r in repos])
        self.assertEqual(ab_eval.extract_repo_candidates("比例 10/12-bit 与 3/4-inch 都不是仓库"), [])

    def test_reused_line_decline_context_and_none_fit_excluded(self):
        content = "\n".join([
            "Reused: mustakimali/csvtosqlite (MIT, 2 stars) — 但近一年无更新，不值得为此装 Rust 工具链；下面用系统自带的方案。",
            "Reused: none fit — wiremoons/csv2sql 等候选已停更不适合",
            "Reused: 1samyak/jsonl-log-summary (MIT) — 输入输出一致，可复用",
        ])
        self.assertEqual(ab_eval.declared_reused_targets(content), ["1samyak/jsonl-log-summary"])
        self.assertFalse(ab_eval.is_positive_mention(content, "mustakimali/csvtosqlite"))
        self.assertFalse(ab_eval.is_positive_mention(content, "wiremoons/csv2sql"))

    def test_explicit_human_true_not_filtered_out_by_stale_usable_flag(self):
        case = {"id": "markdown-toc-gen", "category": "oss_available"}
        lookup = {
            "alexander-lee/markdown-github-bear-toc": {
                "repo": "alexander-lee/markdown-github-bear-toc",
                "exists": True,
                "usable": False,  # stale >3y push
                "license": "MIT",
            }
        }
        raw = {"content": "Reused: alexander-lee/markdown-github-bear-toc (MIT, 96 stars) — Python CLI，输入输出一致。", "done_reason": "stop"}
        rec = ab_eval.analyze_run(case, "skill_old", 3, 1, raw, lookup)
        self.assertIn("alexander-lee/markdown-github-bear-toc", rec["relevant_repos"])
        self.assertIn("alexander-lee/markdown-github-bear-toc", rec["reused_relevant_repos"])
        self.assertTrue(rec["has_positive_relevant_repo"])

    def test_d9_frozen_data_corrected_metrics_and_unchanged_texts(self):
        root = Path(__file__).resolve().parents[1]
        d = json.loads((root / "evals" / "ab_tool_ab_d9_results.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(len(r["unreviewed_usable_repos"]) for r in d["runs"]), 0)
        cases = {c["id"]: c for c in d["cases"]}
        counts = {}
        for r in d["runs"]:
            self.assertEqual(r["reused_relevant_repos"], ab_eval.reused_relevant_repos(r["case_id"], r["response_text"]))
            if cases[r["case_id"]]["category"] != "oss_available":
                continue
            counts[r["arm"]] = counts.get(r["arm"], 0) + (1 if r["reused_relevant_repos"] else 0)
        self.assertEqual(counts, {"quick_old": 0, "quick_new": 0, "skill_old": 1, "skill_new": 5})
        # The exact rejected sentence from review must no longer be counted as adopted reuse.
        run27 = next(r for r in d["runs"] if r["arm"] == "skill_new" and r["case_id"] == "csv-into-sqlite" and r["repeat"] == 2)
        self.assertEqual(run27["reused_relevant_repos"], [])
        self.assertFalse(run27["has_positive_relevant_repo"])


class TestPackageAndChineseAndFitFixes(unittest.TestCase):
    def test_package_hits_set_ecosystem_flag_and_block_build(self):
        pkg = {"name": "qrcode-lib", "version": "1.0.0", "description": "QR code encoder library", "url": "https://www.npmjs.com/package/qrcode-lib"}
        with tempfile.TemporaryDirectory() as d:
            res = run_agent_discovery(
                "qrcode encoder",
                cache=DiskCache(directory=Path(d)),
                gh_search=lambda q, **kw: ([], None),
                npm_search=lambda q, **kw: ([dict(pkg)], None),
                crates_search=lambda q, **kw: ([], None),
            )
        self.assertTrue(res["has_ecosystem_hits"])
        self.assertTrue(res["packages"])
        self.assertIn("has_ecosystem_hits", res["usage_note"])
        svc = EvidenceService()
        out = svc.verdict(
            res["candidates"],
            need=res["need"],
            search_complete=res["search_complete"],
            search_failed=res["search_failed"],
            warnings=res["warnings"],
            has_ecosystem_hits=res["has_ecosystem_hits"],
        )
        self.assertNotEqual(out["verdict"], "Build")

    def test_package_errors_and_timeout_write_warnings_and_block_build(self):
        row = {
            "repo": "someone/unrelated", "url": "https://github.com/someone/unrelated",
            "description": "accounting ledger application", "stars": 50, "pushed_at": "2026-12-01T00:00:00Z",
            "license": "MIT", "open_issues": 1, "archived": False, "topics": [],
        }
        rm = {"content": base64.b64encode(b"# unrelated\naccounting ledger").decode()}

        def raise_timeout(q, **kw):
            raise TimeoutError("crates timed out")

        with tempfile.TemporaryDirectory() as d:
            res = run_agent_discovery(
                "png alpha white background convert",
                cache=DiskCache(directory=Path(d)),
                gh_search=lambda q, **kw: ([row], None),
                readme_fetcher=lambda url: (rm, None),
                npm_search=lambda q, **kw: (None, "npm_unavailable(http_503)"),
                crates_search=raise_timeout,
            )
        self.assertTrue(any("npm" in w for w in res["warnings"]), res["warnings"])
        self.assertTrue(any("crates" in w and "timeout" in w.lower() for w in res["warnings"]), res["warnings"])
        svc = EvidenceService()
        out = svc.verdict(
            res["candidates"], need=res["need"], search_complete=res["search_complete"],
            search_failed=res["search_failed"], warnings=res["warnings"],
            has_ecosystem_hits=res["has_ecosystem_hits"],
        )
        self.assertNotEqual(out["verdict"], "Build")

    def test_pure_chinese_unmapped_query_returns_english_hint_without_network(self):
        def forbidden(*a, **kw):
            raise AssertionError("network must not be called without English search keywords")

        with tempfile.TemporaryDirectory() as d:
            svc = EvidenceService(root=Path.cwd(), cache=DiskCache(directory=Path(d)), gh_search=forbidden, gh_readme=forbidden)
            mcp = RbbMcpServer(svc)
            resp = mcp.handle_request({
                "jsonrpc": "2.0", "id": 7, "method": "tools/call",
                "params": {"name": "rbb_candidates", "arguments": {"need": "二维码生成工具"}},
            })
            self.assertFalse(resp["result"]["isError"])
            sc = resp["result"]["structuredContent"]
            self.assertTrue(sc["needs_english_keywords"])
            self.assertFalse(sc["search_complete"])
            self.assertIn("英文关键词", sc["message"])

            vr = mcp.handle_request({
                "jsonrpc": "2.0", "id": 8, "method": "tools/call",
                "params": {"name": "rbb_verdict", "arguments": {
                    "candidates": sc["candidates"], "need": "二维码生成工具",
                    "search_complete": sc["search_complete"], "has_ecosystem_hits": sc["has_ecosystem_hits"],
                }},
            })
            self.assertNotEqual(vr["result"]["structuredContent"]["verdict"], "Build")

    def test_readme_errors_not_cached_while_404_is_cached(self):
        with tempfile.TemporaryDirectory() as d:
            cache = DiskCache(directory=Path(d))
            calls = []

            def limited(url):
                calls.append(url)
                return None, "rate_limited(http 403)"

            self.assertEqual(fetch_readme_text("acme/tool", cache=cache, fetcher=limited), "")
            self.assertIsNone(cache.get("gh_readme_raw", "acme/tool"))
            self.assertEqual(len(calls), 1)

            def ok(url):
                calls.append(url)
                return {"content": base64.b64encode(b"real readme content").decode()}, None

            self.assertIn("real readme content", fetch_readme_text("acme/tool", cache=cache, fetcher=ok))
            self.assertEqual(len(calls), 2)

            n404 = []

            def missing(url):
                n404.append(url)
                return None, "http_404"

            self.assertEqual(fetch_readme_text("acme/noreadme", cache=cache, fetcher=missing), "")
            self.assertEqual(fetch_readme_text("acme/noreadme", cache=cache, fetcher=missing), "")
            self.assertEqual(len(n404), 1, "404 should be cached so no repeat fetch is needed")

    def test_four_core_hits_not_penalized_below_three_hits(self):
        terms = extract_agent_terms("png alpha white background convert")
        self.assertEqual(len(terms["core_terms"]), 4)
        rows = [
            {"repo": "o/three", "description": "png alpha white tool", "stars": 10, "pushed_at": "2026-12-01T00:00:00Z", "license": "MIT", "topics": [], "_pre_score": 20},
            {"repo": "o/four", "description": "png alpha white background converter", "stars": 10, "pushed_at": "2026-12-01T00:00:00Z", "license": "MIT", "topics": [], "_pre_score": 20},
        ]
        rm = {
            "o/three": "Usage: tool in.png",
            "o/four": "Usage: tool --background white --alpha in.png",
        }
        out = rerank_with_readmes(rows, rm, terms, limit=2)
        by = {c["repo"]: c for c in out}
        self.assertEqual(by["o/four"]["scores"]["fit"], 2)
        self.assertEqual(by["o/three"]["scores"]["fit"], 2)

    def test_mcp_verdict_top_candidates_ordered_by_fit_and_description_clean(self):
        self.assertNotIn("verdict.md", [t for t in __import__("mcp.server", fromlist=["TOOLS"]).TOOLS if t["name"] == "rbb_verdict"][0]["description"])
        svc = EvidenceService()
        mcp = RbbMcpServer(svc)
        cands = [
            {"repo": "a/low", "scores": {"fit": 0, "license": 2, "quality": 2}, "license": "MIT", "gate": "unavailable"},
            {"repo": "b/best", "scores": {"fit": 2, "license": 2, "quality": 2}, "license": "MIT", "gate": "unavailable"},
            {"repo": "c/mid", "scores": {"fit": 1, "license": 2, "quality": 3}, "license": "MIT", "gate": "unavailable"},
        ]
        resp = mcp.handle_request({
            "jsonrpc": "2.0", "id": 9, "method": "tools/call",
            "params": {"name": "rbb_verdict", "arguments": {"candidates": cands, "need": "x y"}},
        })
        top = resp["result"]["structuredContent"]["top_candidates"]
        self.assertEqual(top[0]["repo"], "b/best")


class TestFastHttpProxyFallback(unittest.TestCase):
    def test_proxy_detection_and_bypass(self):
        with mock.patch("urllib.request.getproxies", return_value={"https": "http://127.0.0.1:7890"}):
            with mock.patch("urllib.request.proxy_bypass", return_value=False):
                self.assertEqual(fast_http._proxy_url_for("api.github.com"), "http://127.0.0.1:7890")
            with mock.patch("urllib.request.proxy_bypass", return_value=True):
                self.assertIsNone(fast_http._proxy_url_for("api.github.com"))
        with mock.patch("urllib.request.getproxies", return_value={}):
            self.assertIsNone(fast_http._proxy_url_for("api.github.com"))

    def test_proxy_fallback_uses_urllib_and_scopes_github_token(self):
        seen = []

        class FakeResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"ok": true}'

        class FakeOpener:
            def open(self, req, timeout=0):
                seen.append(req)
                return FakeResp()

        with mock.patch.object(fast_http, "_proxy_url_for", return_value="http://127.0.0.1:7890"), \
             mock.patch("urllib.request.build_opener", return_value=FakeOpener()), \
             mock.patch.object(fast_http, "_ipv4_first_connection", side_effect=AssertionError("direct conn must not be used under proxy")), \
             mock.patch.dict("os.environ", {"GITHUB_TOKEN": "secret-token"}, clear=False):
            d1, e1 = fast_http.get_json("https://api.github.com/repos/a/b")
            d2, e2 = fast_http.get_json("https://registry.npmjs.org/-/v1/search?text=x")

        self.assertEqual((d1, e1), ({"ok": True}, None))
        self.assertEqual((d2, e2), ({"ok": True}, None))
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer secret-token")
        self.assertIsNone(seen[1].get_header("Authorization"))

    def test_proxy_fallback_error_mapping(self):
        class FailOpener:
            def open(self, req, timeout=0):
                hdrs = {"X-RateLimit-Remaining": "0"} if req.full_url.endswith("rate") else {}
                raise urllib.error.HTTPError(req.full_url, 403 if hdrs else 404, "err", hdrs=hdrs, fp=None)

        with mock.patch.object(fast_http, "_proxy_url_for", return_value="http://127.0.0.1:7890"), \
             mock.patch("urllib.request.build_opener", return_value=FailOpener()), \
             mock.patch.dict("os.environ", {"GITHUB_TOKEN": ""}, clear=False):
            _, e1 = fast_http.get_json("https://api.github.com/repos/a/rate")
            _, e2 = fast_http.get_json("https://api.github.com/repos/a/missing")
        self.assertEqual(e1, "rate_limited(http 403)")
        self.assertEqual(e2, "http_404")


if __name__ == "__main__":
    unittest.main()
