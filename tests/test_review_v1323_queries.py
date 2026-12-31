"""Regression tests for v1.3.23 query cleanup & browser verdict header (Issues #4, #9, #12)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from server.research import (
    _is_bare_count_token,
    _is_quantifier_token,
    expand_keywords,
)

_ROOT = Path(__file__).resolve().parents[1]
_BROWSER_RESEARCH_JS = _ROOT / "web" / "assets" / "browser-research.js"


def _run_browser_research_node(body: str) -> dict:
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node not available")
    br_path = json.dumps(str(_BROWSER_RESEARCH_JS))
    script = (
        "const fs = require('fs'); const vm = require('vm');\n"
        "const ctx = { URL, encodeURIComponent, TextEncoder, Uint8Array, Uint32Array, DataView, Blob, setTimeout, clearTimeout };\n"
        "ctx.window = ctx; ctx.globalThis = ctx;\n"
        f"vm.runInNewContext(fs.readFileSync({br_path}, 'utf8'), ctx);\n"
        "const R = ctx.RBBBrowserResearch;\n"
        f"{body}\n"
    )
    proc = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(f"node exited {proc.returncode}: {proc.stderr}")
    return json.loads(proc.stdout)


class TestReviewV1323PythonQueries(unittest.TestCase):
    def test_quantifier_and_bare_count_helper_contracts(self):
        # Preserve _is_quantifier_token contract for bare digits
        for bare in ("500", "1000", "30", "50", "2048", "360"):
            with self.subTest(bare=bare):
                self.assertFalse(_is_quantifier_token(bare))

        # Dedicated bare count helper excludes pure integers except domain numeric names
        for count_tok in ("500", "1000", "30", "50", "44"):
            with self.subTest(count_tok=count_tok):
                self.assertTrue(_is_bare_count_token(count_tok))
        for kept in ("2048", "360", "4k", "5g", "2d", "3d", "utf8", "h264", "sqlite3"):
            with self.subTest(kept=kept):
                self.assertFalse(_is_bare_count_token(kept))

    def test_bare_counts_and_spaced_quantifiers_stripped(self):
        resize = expand_keywords("resize 1000 images")
        self.assertNotIn("1000", resize["english_terms"])
        self.assertEqual(resize["english_terms"], ["resize", "images"])
        for q in resize["queries"]:
            self.assertNotIn("1000", q.lower().split())

        logs = expand_keywords("clean logs older than 30 days")
        for dropped in ("30", "days"):
            self.assertNotIn(dropped, logs["english_terms"])
            for q in logs["queries"]:
                self.assertNotIn(dropped, q.lower().split())
        self.assertIn("clean", logs["english_terms"])
        self.assertIn("logs", logs["english_terms"])

        csv_imp = expand_keywords("import 50 MB csv to sqlite")
        for dropped in ("50", "mb"):
            self.assertNotIn(dropped, csv_imp["english_terms"])
            for q in csv_imp["queries"]:
                self.assertNotIn(dropped, q.lower().split())
        self.assertIn("csv", csv_imp["english_terms"])
        self.assertIn("sqlite", csv_imp["english_terms"])

        more_spaced = expand_keywords("timeout 100 ms 44.1 kHz 1080 p audio transcoder")
        for dropped in ("100", "ms", "44", "1", "khz", "1080", "p"):
            self.assertNotIn(dropped, more_spaced["english_terms"])
        self.assertEqual(more_spaced["english_terms"], ["timeout", "audio", "transcoder"])

    def test_domain_numeric_and_alphanumeric_tokens_preserved(self):
        cases = [
            ("2048 game", "2048"),
            ("360 viewer", "360"),
            ("4K video upscaler", "4k"),
            ("5G monitor", "5g"),
            ("2D 3D utf8 h264 sqlite3 engine", "2d"),
        ]
        for need, expected in cases:
            with self.subTest(need=need):
                exp = expand_keywords(need)
                self.assertIn(expected, exp["english_terms"])
                self.assertTrue(exp["queries"])
                self.assertIn(expected, exp["queries"][0].lower().split())

        tech = expand_keywords("2D 3D utf8 h264 sqlite3")
        self.assertEqual(tech["english_terms"], ["2d", "3d", "utf8", "h264", "sqlite3"])

    def test_decimal_quantifier_no_stray_44_and_filenames_preserved(self):
        zh_mp3 = expand_keywords("把 44.1khz 音频转成 mp3")
        self.assertNotIn("44", zh_mp3["english_terms"])
        self.assertNotIn("1khz", zh_mp3["english_terms"])
        self.assertIn("mp3", zh_mp3["english_terms"])
        for q in zh_mp3["queries"]:
            self.assertNotIn("44", q.lower().split())

        zh_wav = expand_keywords("把 44.1khz 音频转为 wav")
        self.assertNotIn("44", zh_wav["english_terms"])
        self.assertIn("wav", zh_wav["english_terms"])

        long_en = expand_keywords("convert 44.1khz audio files into clean wav tracks quickly")
        self.assertNotIn("44", long_en["english_terms"])
        self.assertNotIn("1khz", long_en["english_terms"])
        self.assertIn("audio", long_en["english_terms"])
        self.assertIn("wav", long_en["english_terms"])
        for q in long_en["queries"]:
            self.assertNotIn("44", q.lower().split())

        # Filenames with dots still split cleanly
        bm = expand_keywords("dedup bookmarks.html")
        self.assertIn("bookmarks", bm["english_terms"])
        self.assertIn("html", bm["english_terms"])

    def test_fallback_when_all_tokens_are_counts_or_spaced_quantifiers(self):
        for only_quant in ("50 MB", "1000", "50MB 10GB"):
            with self.subTest(only_quant=only_quant):
                exp = expand_keywords(only_quant)
                self.assertTrue(exp["english_terms"])
                self.assertTrue(exp["queries"])


class TestReviewV1323BrowserResearchJS(unittest.TestCase):
    def test_js_quantifiers_bare_counts_decimals_and_domain_tokens(self):
        cases = {
            "resize": "resize 1000 images",
            "logs": "clean logs older than 30 days",
            "csv": "import 50 MB csv to sqlite",
            "spaced": "timeout 100 ms 44.1 kHz 1080 p audio transcoder",
            "g2048": "2048 game",
            "v360": "360 viewer",
            "v4k": "4K video upscaler",
            "m5g": "5G monitor",
            "tech": "2D 3D utf8 h264 sqlite3",
            "zh_mp3": "把 44.1khz 音频转成 mp3",
            "zh_wav": "把 44.1khz 音频转为 wav",
            "short_dec": "44.1khz audio wav",
            "long_dec": "convert 44.1khz audio files into clean wav tracks quickly",
            "bookmarks_zh": "把 bookmarks.html 去重",
            "only_spaced": "50 MB",
            "only_count": "1000",
        }
        body = (
            f"const cases = {json.dumps(cases, ensure_ascii=False)};\n"
            "const out = {};\n"
            "for (const [k, need] of Object.entries(cases)) {\n"
            "  out[k] = { exp: R.expandNeedKeywords(need), q: R.buildSearchQuery(need, 64) };\n"
            "}\n"
            "process.stdout.write(JSON.stringify(out));\n"
        )
        res = _run_browser_research_node(body)

        # resize 1000 images
        self.assertNotIn("1000", res["resize"]["exp"]["englishTerms"])
        self.assertEqual(res["resize"]["exp"]["englishTerms"], ["resize", "images"])
        self.assertEqual(res["resize"]["exp"]["coreQuery"], "resize images")
        self.assertEqual(res["resize"]["q"], "resize images")

        # clean logs older than 30 days
        for dropped in ("30", "days"):
            self.assertNotIn(dropped, res["logs"]["exp"]["englishTerms"])
            self.assertNotIn(dropped, res["logs"]["exp"]["coreQuery"].lower().split())
            self.assertNotIn(dropped, res["logs"]["q"].lower().split())
        self.assertIn("clean", res["logs"]["exp"]["englishTerms"])
        self.assertIn("logs", res["logs"]["exp"]["englishTerms"])

        # import 50 MB csv to sqlite
        for dropped in ("50", "mb"):
            self.assertNotIn(dropped, res["csv"]["exp"]["englishTerms"])
            self.assertNotIn(dropped, res["csv"]["exp"]["coreQuery"].lower().split())
            self.assertNotIn(dropped, res["csv"]["q"].lower().split())
        self.assertIn("csv", res["csv"]["exp"]["englishTerms"])
        self.assertIn("sqlite", res["csv"]["exp"]["englishTerms"])
        self.assertIn("csv", res["csv"]["q"].lower().split())
        self.assertIn("sqlite", res["csv"]["q"].lower().split())

        # more spaced quantifiers (100 ms, 44.1 kHz, 1080 p)
        for dropped in ("100", "ms", "44", "1", "khz", "1080", "p"):
            self.assertNotIn(dropped, res["spaced"]["exp"]["englishTerms"])
            self.assertNotIn(dropped, res["spaced"]["exp"]["coreQuery"].lower().split())
        self.assertIn("audio", res["spaced"]["exp"]["englishTerms"])
        self.assertIn("transcoder", res["spaced"]["exp"]["englishTerms"])

        # domain numeric & alphanumeric tokens preserved
        for key, kept in (("g2048", "2048"), ("v360", "360"), ("v4k", "4k"), ("m5g", "5g")):
            with self.subTest(key=key):
                self.assertIn(kept, res[key]["exp"]["englishTerms"])
                self.assertIn(kept, res[key]["exp"]["coreQuery"].lower().split())
                self.assertIn(kept, res[key]["q"].lower().split())
        self.assertEqual(res["tech"]["exp"]["englishTerms"], ["2d", "3d", "utf8", "h264", "sqlite3"])

        # Issue #12: 44.1khz must not emit stray "44" in Chinese, short, or long queries
        for key, must_keep in (
            ("zh_mp3", "mp3"),
            ("zh_wav", "wav"),
            ("short_dec", "wav"),
            ("long_dec", "wav"),
        ):
            with self.subTest(key=key):
                self.assertNotIn("44", res[key]["exp"]["englishTerms"])
                self.assertNotIn("1khz", res[key]["exp"]["englishTerms"])
                self.assertNotIn("44", res[key]["exp"]["coreQuery"].lower().split())
                self.assertNotIn("44", res[key]["q"].lower().split())
                self.assertIn(must_keep, res[key]["exp"]["englishTerms"])

        # Dot-splitting for filenames still works cleanly
        self.assertIn("bookmarks", res["bookmarks_zh"]["exp"]["englishTerms"])
        self.assertIn("html", res["bookmarks_zh"]["exp"]["englishTerms"])

        # Fallback to original tokens when stripping leaves nothing
        for key in ("only_spaced", "only_count"):
            with self.subTest(key=key):
                self.assertTrue(res[key]["exp"]["englishTerms"])
                self.assertTrue(res[key]["exp"]["coreQuery"])
                self.assertTrue(res[key]["q"])

    def test_js_build_verdict_markdown_rebrand_and_marker_compat(self):
        body = (
            "const md = R.buildVerdictMarkdown({\n"
            "  need: 'resize 1000 images',\n"
            "  verdict: 'Join',\n"
            "  reason: 'Mature library available.',\n"
            "  next_action: { kind: 'contribute', text: 'Open PR upstream.' },\n"
            "  candidates: [{\n"
            "    repo: 'lovell/sharp',\n"
            "    url: 'https://github.com/lovell/sharp',\n"
            "    stars: 30000,\n"
            "    pushed_at: '2026-12-20T00:00:00Z',\n"
            "    license: 'Apache-2.0',\n"
            "    open_issues: 12,\n"
            "    prs_welcome: true,\n"
            "    scores: { activity: 2, responsiveness: 2, license: 2, contribution: 2, fit: 2, quality: 2 },\n"
            "    gate: 'green',\n"
            "    evidence: { summary: 'verified' }\n"
            "  }]\n"
            "});\n"
            "const parsed = R.parseVerdictMarkdown(md);\n"
            "process.stdout.write(JSON.stringify({ md, parsed }));\n"
        )
        res = _run_browser_research_node(body)
        md = res["md"]
        self.assertTrue(md.startswith("# Join-Before-Build Verdict\n"))
        self.assertNotIn("# Reuse-Before-Build Verdict", md)
        self.assertIn("<!-- RBB:VERDICT:JSON", md)
        self.assertIsNotNone(res["parsed"])
        self.assertEqual(res["parsed"]["verdict"], "Join")
        self.assertEqual(res["parsed"]["candidates"][0]["repo"], "lovell/sharp")


if __name__ == "__main__":
    unittest.main()
