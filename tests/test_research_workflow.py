from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from server.research import expand_keywords, run_three_round_research
from server.scoring import decide_verdict

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_ROOT = Path(__file__).resolve().parents[1]


class TestThreeRoundResearch(unittest.TestCase):
    def test_chinese_need_expands_into_english_four_categories(self):
        exp = expand_keywords("帮我写一个把长视频自动切成短视频的工具", lang="python")
        self.assertIn("video", exp["english_terms"])
        self.assertIn("shorts", exp["english_terms"])
        self.assertEqual(
            set(exp["categories"].keys()),
            {"function", "domain", "mechanism", "alternative"},
        )
        self.assertGreaterEqual(len(exp["queries"]), 3)

    def test_chinese_cli_needs_expand_into_searchable_english_keywords(self):
        cases = [
            ("视频按场景切片", {"video", "scene", "split"}),
            ("批量清除照片 EXIF GPS", {"exif", "gps", "strip", "photo"}),
            ("按内容哈希找重复文件", {"duplicate", "dedup"}),
            ("HTTP 接口并发压测", {"http", "load", "benchmark", "concurrent"}),
            ("SRT 字幕时间轴偏移", {"srt", "subtitle"}),
            ("Markdown 表格对齐格式化", {"markdown", "table", "format"}),
        ]
        for need, expected_terms in cases:
            with self.subTest(need=need):
                exp = expand_keywords(need)
                terms = set(exp["english_terms"])
                self.assertTrue(
                    expected_terms.issubset(terms),
                    f"{need!r}: expected {expected_terms} in {exp['english_terms']}",
                )
                self.assertEqual(
                    set(exp["categories"].keys()),
                    {"function", "domain", "mechanism", "alternative"},
                )
                self.assertGreaterEqual(len(exp["queries"]), 3)
                for q in exp["queries"]:
                    self.assertIsNone(
                        _CJK_RE.search(q),
                        f"{need!r}: unexpected CJK left in query {q!r}",
                    )

    def test_chinese_dev_utility_hints_strip_raw_cjk_from_queries(self):
        cases = [
            ("长视频按静音切分", {"video", "scene", "split"}),
            ("图片目录去重清理", {"image", "dedup", "duplicate", "clean", "strip"}),
            ("PDF 合并与拆分", {"pdf", "merge", "split"}),
            ("JSON 差异对比", {"json", "diff", "compare"}),
            ("CSV 导入并批量重命名", {"csv", "import", "rename"}),
            ("批量改名", {"rename"}),
            ("定时触发同步任务", {"cron", "schedule", "sync"}),
            ("文件变更触发器", {"cron", "schedule"}),
        ]
        for need, expected_terms in cases:
            with self.subTest(need=need):
                exp = expand_keywords(need)
                terms = set(exp["english_terms"])
                self.assertTrue(
                    expected_terms.issubset(terms),
                    f"{need!r}: expected {expected_terms} in {exp['english_terms']}",
                )
                self.assertTrue(exp["queries"])
                for q in exp["queries"]:
                    self.assertIsNone(
                        _CJK_RE.search(q),
                        f"{need!r}: unexpected CJK left in query {q!r}",
                    )

    def test_three_round_research_collects_provenance_and_pr_welcome_signal(self):
        def fake_gh(query: str, *, limit: int = 6, cache=None):
            return [
                {
                    "repo": "acme/autoclip",
                    "url": "https://github.com/acme/autoclip",
                    "description": "video shorts auto clipper",
                    "stars": 1800,
                    "pushed_at": "2026-12-20T00:00:00Z",
                    "license": "MIT",
                    "open_issues": 14,
                    "archived": False,
                    "topics": ["video", "shorts"],
                }
            ], None

        def fake_issues(query: str, *, repo: str = "", limit: int = 5, cache=None):
            return [
                {
                    "repo": "acme/autoclip",
                    "number": 212,
                    "title": "Add subtitle highlight detection",
                    "state": "open",
                    "comments": 9,
                    "labels": ["PR welcome"],
                    "pr_welcome": True,
                    "url": "https://github.com/acme/autoclip/issues/212",
                }
            ], None

        def fake_npm(q: str, *, limit: int = 4, cache=None):
            return [{"registry": "npm", "name": "video-clipper", "version": "1.0.0", "url": "https://npmjs.com/package/video-clipper"}], None

        def fake_crates(q: str, *, limit: int = 4, cache=None):
            return [{"registry": "crates.io", "name": "clip-rs", "version": "0.4.0", "url": "https://crates.io/crates/clip-rs"}], None

        def fake_pypi(name: str, *, cache=None):
            return {"registry": "pypi", "name": name, "version": "0.9.0", "url": f"https://pypi.org/project/{name}/"}, None

        def fake_hn(q: str, *, limit: int = 5, cache=None):
            return [{"source": "hacker_news", "title": "Show HN: AutoClip", "points": 240, "comments": 55, "url": "https://github.com/acme/autoclip", "hn_url": "https://news.ycombinator.com/item?id=1"}], None

        dossier = run_three_round_research(
            "长视频切短视频工具",
            lang="python",
            gh_search=fake_gh,
            gh_issues=fake_issues,
            npm_search=fake_npm,
            crates_search=fake_crates,
            pypi_lookup=fake_pypi,
            hn_search=fake_hn,
        )
        self.assertEqual(len(dossier["candidates"]), 1)
        cand = dossier["candidates"][0]
        self.assertTrue(cand["prs_welcome"])
        self.assertTrue(cand["found_via"])
        self.assertEqual(len(dossier["rounds"]["round2_ecosystem"]["npm"]), 1)
        self.assertEqual(len(dossier["rounds"]["round2_ecosystem"]["crates"]), 1)
        self.assertEqual(len(dossier["rounds"]["round2_ecosystem"]["pypi"]), 1)
        self.assertEqual(len(dossier["rounds"]["round3_people"]["github_issues"]), 1)
        self.assertEqual(len(dossier["rounds"]["round3_people"]["discussions"]), 1)
        self.assertGreaterEqual(len(dossier["manual_checklist"]), 7)
        self.assertTrue(dossier["needs_wider_search"])
        self.assertTrue(dossier["search_complete"])
        self.assertFalse(dossier["search_failed"])

    def test_offline_degradation_never_invents_candidates_and_returns_checklist(self):
        dossier = run_three_round_research(
            "obsidian note sync",
            gh_search=lambda q, **kw: ([], "network_error(URLError)"),
            gh_issues=lambda q, **kw: ([], "network_error(URLError)"),
            npm_search=lambda q, **kw: ([], "network_error(URLError)"),
            crates_search=lambda q, **kw: ([], "network_error(URLError)"),
            pypi_lookup=lambda n, **kw: (None, "network_error(URLError)"),
            hn_search=lambda q, **kw: ([], "network_error(URLError)"),
        )
        self.assertEqual(dossier["candidates"], [])
        self.assertFalse(dossier["search_complete"])
        self.assertTrue(dossier["search_failed"])
        self.assertTrue(dossier["warnings"])
        self.assertGreaterEqual(len(dossier["manual_checklist"]), 7)
        verdict = decide_verdict(
            dossier["candidates"],
            need="obsidian note sync",
            search_complete=dossier["search_complete"],
            search_failed=dossier["search_failed"],
            warnings=dossier["warnings"],
        )
        self.assertEqual(verdict["verdict"], "Unverified")
        self.assertEqual(verdict["next_action"]["kind"], "manual_checklist")

    def test_chinese_query_without_hints_marks_fit_unavailable_and_unverified(self):
        dossier = run_three_round_research(
            "给猫咪算命的占卜小程序",
            gh_search=lambda q, **kw: (
                [
                    {
                        "repo": "facebook/react",
                        "url": "https://github.com/facebook/react",
                        "description": "The library for web and native user interfaces",
                        "stars": 230000,
                        "pushed_at": "2026-12-20T00:00:00Z",
                        "license": "MIT",
                        "open_issues": 800,
                        "archived": False,
                        "topics": ["react", "ui"],
                    }
                ],
                None,
            ),
            gh_issues=lambda q, **kw: ([], None),
            npm_search=lambda q, **kw: ([], None),
            crates_search=lambda q, **kw: ([], None),
            pypi_lookup=lambda n, **kw: (None, None),
            hn_search=lambda q, **kw: ([], None),
        )
        self.assertEqual(len(dossier["candidates"]), 1)
        cand = dossier["candidates"][0]
        self.assertEqual(cand["scores"]["fit"], "unavailable")
        self.assertEqual(cand["gate"], "unavailable")
        verdict = decide_verdict(
            dossier["candidates"],
            need=dossier["need"],
            search_complete=dossier["search_complete"],
            search_failed=dossier["search_failed"],
            warnings=dossier["warnings"],
        )
        self.assertEqual(verdict["verdict"], "Unverified")
        self.assertNotEqual(verdict["verdict"], "Join")
        self.assertNotEqual(verdict["verdict"], "Build")

    def test_mixed_cjk_ascii_query_with_tool_hint_still_marks_unmatched_english_unavailable(self):
        dossier = run_three_round_research(
            "做一个 markdown 表格工具",
            gh_search=lambda q, **kw: (
                [
                    {
                        "repo": "owner/table-generator",
                        "url": "https://github.com/owner/table-generator",
                        "description": "Generate HTML tables",
                        "stars": 500,
                        "pushed_at": "2026-12-20T00:00:00Z",
                        "license": "MIT",
                        "open_issues": 4,
                        "archived": False,
                        "topics": ["tables"],
                    }
                ],
                None,
            ),
            gh_issues=lambda q, **kw: ([], None),
            npm_search=lambda q, **kw: ([], None),
            crates_search=lambda q, **kw: ([], None),
            pypi_lookup=lambda n, **kw: (None, None),
            hn_search=lambda q, **kw: ([], None),
        )
        cand = dossier["candidates"][0]
        self.assertEqual(cand["scores"]["fit"], "unavailable")
        verdict = decide_verdict(
            dossier["candidates"],
            need=dossier["need"],
            search_complete=dossier["search_complete"],
            search_failed=dossier["search_failed"],
            warnings=dossier["warnings"],
        )
        self.assertEqual(verdict["verdict"], "Unverified")

    def test_round2_failure_sets_search_failed_true(self):
        dossier = run_three_round_research(
            "pomodoro timer",
            gh_search=lambda q, **kw: ([], None),
            gh_issues=lambda q, **kw: ([], None),
            npm_search=lambda q, **kw: ([], "network_error(URLError)"),
            crates_search=lambda q, **kw: ([], None),
            pypi_lookup=lambda n, **kw: (None, None),
            hn_search=lambda q, **kw: ([], None),
        )
        self.assertFalse(dossier["search_complete"])
        self.assertTrue(dossier["search_failed"])
        verdict = decide_verdict(
            dossier["candidates"],
            need=dossier["need"],
            search_complete=dossier["search_complete"],
            search_failed=dossier["search_failed"],
            warnings=dossier["warnings"],
        )
        self.assertEqual(verdict["verdict"], "Unverified")

    def test_expand_keywords_filters_connector_stopwords_on_short_queries(self):
        exp = expand_keywords("PDF merge and split")
        self.assertEqual(exp["english_terms"], ["pdf", "merge", "split"])
        self.assertNotIn("and", exp["english_terms"])
        for q in exp["queries"]:
            self.assertNotIn("and", q.split())
        self.assertEqual(
            exp["queries"][0],
            "pdf merge split in:name,description,topics archived:false",
        )
        self.assertEqual(
            exp["queries"][1],
            "pdf merge in:name,description,topics archived:false",
        )
        self.assertEqual(exp["queries"][2], "awesome pdf archived:false")
        self.assertEqual(exp["queries"][3], "pdf merge split plugin OR extension OR cli")

        # Only connector stopwords: falls back to unfiltered tokens instead of empty.
        only_connectors = expand_keywords("the and or")
        self.assertEqual(only_connectors["english_terms"], ["the", "and", "or"])
        self.assertTrue(only_connectors["queries"])

    def test_expand_keywords_caps_core_at_three_terms_with_two_term_backoff_and_in_qualifier(self):
        for need, expected_primary, expected_backoff in (
            (
                "video ffmpeg clip scene",
                "video ffmpeg clip in:name,description,topics archived:false",
                "video ffmpeg in:name,description,topics archived:false",
            ),
            (
                "jpg exif gps image",
                "jpg exif gps in:name,description,topics archived:false",
                "jpg exif in:name,description,topics archived:false",
            ),
        ):
            with self.subTest(need=need):
                exp = expand_keywords(need)
                primary_keywords = [
                    tok for tok in exp["queries"][0].split() if ":" not in tok
                ]
                self.assertLessEqual(len(primary_keywords), 3)
                self.assertEqual(exp["queries"][0], expected_primary)
                self.assertEqual(exp["queries"][1], expected_backoff)
                self.assertIn("in:name,description,topics", exp["queries"][0])
                self.assertIn("in:name,description,topics", exp["queries"][1])

        with_lang = expand_keywords("video ffmpeg clip scene", lang="python")
        self.assertEqual(
            with_lang["queries"][0],
            "video ffmpeg clip language:python in:name,description,topics archived:false",
        )
        self.assertEqual(
            with_lang["queries"][1],
            "video ffmpeg language:python in:name,description,topics archived:false",
        )

        # Two-term input deduplicates narrow_core == core so no duplicate backoff query is emitted.
        two_terms = expand_keywords("pomodoro timer")
        self.assertEqual(
            two_terms["queries"],
            [
                "pomodoro timer in:name,description,topics archived:false",
                "awesome pomodoro archived:false",
                "pomodoro timer plugin OR extension OR cli",
            ],
        )

    def test_expand_keywords_strips_quantifier_tokens_and_preserves_tech_tokens(self):
        exp = expand_keywords("把 50MB 的 CSV 导入 SQLite 并去重汇总")
        self.assertNotIn("50mb", exp["english_terms"])
        self.assertEqual(exp["english_terms"][:3], ["csv", "sqlite", "import"])
        self.assertIn("dedup", exp["english_terms"])
        self.assertTrue(exp["queries"])
        for q in exp["queries"]:
            self.assertNotIn("50mb", q.lower())
            self.assertIsNone(_CJK_RE.search(q), f"unexpected CJK in query {q!r}")
        self.assertTrue(exp["queries"][0].startswith("csv sqlite "))

        mixed = expand_keywords("10GB 500ms 1080p mp4 h264 utf8 sqlite3")
        for dropped in ("10gb", "500ms", "1080p"):
            self.assertNotIn(dropped, mixed["english_terms"])
            for q in mixed["queries"]:
                self.assertNotIn(dropped, q.lower().split())
        self.assertEqual(mixed["english_terms"], ["mp4", "h264", "utf8", "sqlite3"])

        quantifiers = (
            "50MB 10GB 100KB 2TB 1PB 64KiB 512MiB 1GiB 2TiB "
            "500ms 100us 50ns 30s 10sec 30secs 5min 10mins 2hr 24hrs "
            "1080p 30days 14days 100px 12pt 16dp 300dpi 72ppi 60hz 44.1khz 100mhz 2.4ghz "
            "60fps 128bps 320kbps 100mbps 10gbps 1.5GB csv"
        )
        q_exp = expand_keywords(quantifiers)
        self.assertEqual(q_exp["english_terms"], ["csv"])

        # A-3667 #4: domain terms and pure numbers stay; all-quantifier query falls back to originals.
        for domain_q, kept in (
            ("2048 game", "2048"),
            ("4K video upscaler", "4k"),
            ("5G monitor", "5g"),
            ("360 viewer", "360"),
        ):
            self.assertIn(kept, expand_keywords(domain_q)["english_terms"])
        self.assertNotIn("30days", expand_keywords("30days log retention")["english_terms"])
        all_q = expand_keywords("50MB 10GB")
        self.assertEqual(all_q["english_terms"], ["50mb", "10gb"])

        tech_tokens = [
            "utf8", "crc16", "crc32", "sha256", "base64", "mp3", "mp4",
            "h264", "h265", "av1", "sqlite3", "python3", "http2", "http3",
            "mv3", "i18n", "k8s", "s3", "oauth2", "v2", "2d", "3d", "7z",
        ]
        tech_exp = expand_keywords(" ".join(tech_tokens))
        self.assertEqual(tech_exp["english_terms"], tech_tokens)

    def test_browser_research_js_quantifier_stripping_parity(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        br_path = json.dumps(str(_ROOT / "web" / "assets" / "browser-research.js"))
        tech_tokens = [
            "utf8", "crc16", "crc32", "sha256", "base64", "mp3", "mp4",
            "h264", "h265", "av1", "sqlite3", "python3", "http2", "http3",
            "mv3", "i18n", "k8s", "s3", "oauth2", "v2", "2d", "3d", "7z",
        ]
        script = (
            "const fs = require('fs'); const vm = require('vm');\n"
            "const ctx = { URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout };\n"
            "ctx.window = ctx; ctx.globalThis = ctx;\n"
            f"vm.runInNewContext(fs.readFileSync({br_path}, 'utf8'), ctx);\n"
            "const R = ctx.RBBBrowserResearch;\n"
            "const zhNeed = '把 50MB 的 CSV 导入 SQLite 并去重汇总';\n"
            "const mixedNeed = '10GB 500ms 1080p mp4 h264 utf8 sqlite3';\n"
            "const shortNeed = '50MB 10GB csv sqlite';\n"
            "const quantNeed = '50MB 10GB 100KB 2TB 500ms 30s 5min 1080p 30days 100px 300dpi 60fps 100mbps 1.5GB csv';\n"
            "const domainNeed = '2048 game 4K video upscaler 5G monitor';\n"
            f"const techNeed = {json.dumps(' '.join(tech_tokens))};\n"
            "process.stdout.write(JSON.stringify({\n"
            "  zh: { exp: R.expandNeedKeywords(zhNeed), q: R.buildSearchQuery(zhNeed, 64) },\n"
            "  mixed: { exp: R.expandNeedKeywords(mixedNeed), q: R.buildSearchQuery(mixedNeed, 64) },\n"
            "  short: { exp: R.expandNeedKeywords(shortNeed), q: R.buildSearchQuery(shortNeed, 64) },\n"
            "  quant: { exp: R.expandNeedKeywords(quantNeed), q: R.buildSearchQuery(quantNeed, 64) },\n"
            "  domain: R.expandNeedKeywords(domainNeed).englishTerms,\n"
            "  tech: R.expandNeedKeywords(techNeed).englishTerms\n"
            "}));\n"
        )
        proc = subprocess.run(
            [node, "-e", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout)

        zh_exp = res["zh"]["exp"]
        self.assertNotIn("50mb", zh_exp["englishTerms"])
        self.assertNotIn("50mb", zh_exp["coreQuery"].lower())
        self.assertNotIn("50mb", res["zh"]["q"].lower())
        self.assertIn("csv", zh_exp["coreQuery"].lower().split())
        self.assertIn("sqlite", zh_exp["coreQuery"].lower().split())
        self.assertIsNone(_CJK_RE.search(res["zh"]["q"]))

        mixed_exp = res["mixed"]["exp"]
        for dropped in ("10gb", "500ms", "1080p"):
            self.assertNotIn(dropped, mixed_exp["englishTerms"])
            self.assertNotIn(dropped, mixed_exp["coreQuery"].lower().split())
        self.assertEqual(mixed_exp["englishTerms"], ["mp4", "h264", "utf8", "sqlite3"])
        self.assertEqual(mixed_exp["coreQuery"], "mp4 h264 utf8 sqlite3")

        self.assertEqual(res["short"]["exp"]["coreQuery"], "csv sqlite")
        self.assertEqual(res["quant"]["exp"]["englishTerms"], ["csv"])
        self.assertEqual(res["quant"]["q"], "csv")
        for kept in ("2048", "4k", "5g"):
            self.assertIn(kept, res["domain"])
        self.assertEqual(res["tech"], tech_tokens)


if __name__ == "__main__":
    unittest.main()
