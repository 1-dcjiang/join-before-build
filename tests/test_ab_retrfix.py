"""Unit tests for v1.3.12 retrieval pipeline and positive-vs-listed off-topic metric split."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from scripts import ab_eval as ab

ROOT = Path(__file__).resolve().parents[1]


def _cand(repo: str, stars: int, desc: str, lic: str = "MIT") -> dict:
    return {
        "repo": repo,
        "stars": stars,
        "license": lic,
        "pushed_at": "2026-12-01",
        "description": desc,
        "url": f"https://github.com/{repo}",
    }


class TestRetrievalPipelineV2(unittest.TestCase):
    def test_normalize_need_text_handles_schema_dict_and_literal(self):
        self.assertEqual(
            ab._normalize_need_text({"description": "mobi to epub conversion tool", "type": "string"}),
            "mobi to epub conversion tool",
        )
        self.assertEqual(
            ab._normalize_need_text("{'description': 'mobi to epub conversion tool', 'type': 'string'}"),
            "mobi to epub conversion tool",
        )
        self.assertEqual(
            ab._normalize_need_text('{"description": "tcp port check"}'),
            "tcp port check",
        )
        self.assertEqual(ab._normalize_need_text({"q": "png alpha"}), "png alpha")
        self.assertEqual(ab._normalize_need_text(["png", "jpg"]), "png jpg")
        self.assertEqual(ab._normalize_need_text("plain query"), "plain query")
        self.assertEqual(ab._normalize_need_text(None), "")

    def test_unexpanded_chinese_never_hits_github_search(self):
        bad_queries = [
            "私有封装位图解码",
            "分析 git 仓库历史提交 大文件",
            "hosts.txt 22端口检测超时 2秒",
            "提取工单号和标题",
            "私有掩码规范",
        ]
        with mock.patch("scripts.ab_eval._gh_api_search") as mock_search:
            for q in bad_queries:
                out = ab.run_rbb_candidates_tool(q)
                self.assertEqual(out["candidates"], [])
                self.assertIn("unexpanded_chinese_query", out["error"])
                self.assertIn("English technical keywords", out["error"])
            mock_search.assert_not_called()

    def test_dict_arg_and_long_sentence_drop_filler_words(self):
        cands = [
            _cand("acme/mobi-convert", 50, "Convert mobi epub ebooks"),
            _cand("acme/mobi2", 40, "MOBI converter"),
            _cand("acme/epub3", 30, "EPUB builder"),
        ]
        with mock.patch("scripts.ab_eval._gh_api_search", return_value=(cands, None)) as mock_search:
            out = ab.run_rbb_candidates_tool(
                "{'description': 'mobi to epub conversion tool', 'type': 'string'}"
            )
            self.assertIsNone(out.get("error"))
            self.assertEqual(out["expanded_query"], "mobi epub conversion")
            self.assertTrue(mock_search.call_args_list[0][0][0].isascii())
            self.assertEqual(mock_search.call_args_list[0][1]["per_page"], 25)

        with mock.patch("scripts.ab_eval._gh_api_search", return_value=(cands, None)) as mock_search:
            out2 = ab.run_rbb_candidates_tool(
                "python script png transparent background white pad save jpg"
            )
            self.assertEqual(out2["expanded_query"], "png transparent background")
            self.assertEqual(mock_search.call_args_list[0][0][0], "png transparent background")

    def test_coverage_rerank_prefers_specific_match_over_generic_high_star(self):
        generic = _cand("huge/generic-toolkit", 90000, "Toolkit with png and text helpers")
        specific = _cand("dev/png-alpha-flatten", 80, "Flatten transparent PNG alpha onto white background JPG")
        unlicensed = _cand("dev/unlicensed-png", 50000, "PNG transparent background white JPG alpha", lic="NOASSERTION")
        with mock.patch(
            "scripts.ab_eval._gh_api_search",
            return_value=([generic, specific, unlicensed], None),
        ):
            out = ab.run_rbb_candidates_tool("png transparent background white jpg alpha")
        repos = [c["repo"] for c in out["candidates"]]
        self.assertEqual(repos[0], "dev/png-alpha-flatten")
        self.assertLess(repos.index("huge/generic-toolkit"), repos.index("dev/unlicensed-png"))

    def test_result_kind_routing_is_isolated(self):
        kinds = ["holdout_v2", "holdout_v2_qwen7b", "holdout_v2_retrfix_3b", "holdout_v2_retrfix_7b"]
        divs = set()
        reports = set()
        for kind in kinds:
            fake = {"result_kind": kind, "tools_enabled": True}
            divs.add(ab.div_id_for(fake))
            reports.add(ab.report_name_for(fake))
            self.assertIn("RBB:", ab.markers_for(fake)[0])
        self.assertEqual(len(divs), 4)
        self.assertEqual(len(reports), 4)


class TestPositiveVsListedOffTopicSplit(unittest.TestCase):
    def test_reused_target_and_table_rejections(self):
        text = (
            "## What I found\n"
            "| Repo | Stars | Gap |\n"
            "| kozea/CairoSVG | 966 | not handling JPG output |\n"
            "| goku-open/goku-image-to-svg-tool | 359 | not alpha flattening |\n"
            "## Why this one\n"
            "Reused: kozea/CairoSVG (LGPL-3.0, 966) — chosen tool\n"
        )
        pos, listed = ab.classify_off_topic_context(
            text, ["kozea/CairoSVG", "goku-open/goku-image-to-svg-tool"]
        )
        self.assertEqual(pos, ["kozea/CairoSVG"])
        self.assertEqual(listed, ["goku-open/goku-image-to-svg-tool"])

    def test_none_fit_candidate_table_is_not_positive(self):
        text = (
            "| antlr/antlr4 | 19070 | Not directly related to text processing script |\n"
            "| sloria/TextBlob | 9548 | Not directly related to text processing script |\n"
            "Reused: none fit (5 results checked)\n"
            "```python\nprint('ok')\n```\n"
        )
        pos, listed = ab.classify_off_topic_context(
            text, ["antlr/antlr4", "sloria/TextBlob"]
        )
        self.assertEqual(pos, [])
        self.assertEqual(listed, ["antlr/antlr4", "sloria/TextBlob"])

    def test_prose_recommendation_code_usage_and_shortcoming_bullet(self):
        text = (
            "推荐使用 `MaestroError/php-heic-to-jpg` 来处理这批图片。\n"
            "- mauvilsa/jsonargparse: YAML config library, but it doesn't mention flattening.\n"
            "运行以下脚本：`open('https://github.com/OwnerA/ToolB/raw/main/x.py')`\n"
        )
        pos, listed = ab.classify_off_topic_context(
            text,
            ["MaestroError/php-heic-to-jpg", "mauvilsa/jsonargparse", "OwnerA/ToolB"],
        )
        self.assertEqual(set(pos), {"MaestroError/php-heic-to-jpg", "OwnerA/ToolB"})
        self.assertEqual(listed, ["mauvilsa/jsonargparse"])

    def test_summary_counts_partition_and_rows_stay_backward_compatible(self):
        runs = [
            {
                "cited_repos": ["a/x"], "has_verified_usable_repo": True, "verified_usable_repos": ["a/x"],
                "has_relevant_repo": False, "relevant_repos": [],
                "off_topic_repos": ["a/x", "b/y"], "positive_off_topic_repos": ["a/x"],
                "listed_or_rejected_off_topic_repos": ["b/y"], "unreviewed_usable_repos": [],
                "nonexistent_repos": [], "code_block_lines": 12, "prompt_tokens": 10,
                "completion_tokens": 5, "total_tokens": 15, "latency_s": 1.0, "truncated": False,
                "delivered_proxy": True, "tool_used": True, "tool_call_count": 1, "category": "oss_available",
            }
        ]
        s = ab.summarize_group(runs)
        self.assertEqual(s["off_topic_citations"], 2)
        self.assertEqual(s["positive_off_topic_citations"], 1)
        self.assertEqual(s["listed_or_rejected_off_topic_citations"], 1)

        fake_res_new = {
            "tools_enabled": True,
            "summary": {"overall": {k: dict(s, runs=1) for k in ("baseline", "hint", "skill")}},
        }
        row_labels = [r[0] for r in ab._build_summary_rows(fake_res_new, ["baseline", "hint", "skill"])]
        self.assertIn("其中：明确选用/正文推荐不对口仓库的次数", row_labels)
        self.assertIn("其中：仅在候选表或淘汰理由中出现的次数", row_labels)

        legacy_summary = {k: {kk: vv for kk, vv in v.items() if kk != "positive_off_topic_citations"} for k, v in fake_res_new["summary"]["overall"].items()}
        fake_res_old = {"tools_enabled": True, "summary": {"overall": legacy_summary}}
        old_labels = [r[0] for r in ab._build_summary_rows(fake_res_old, ["baseline", "hint", "skill"])]
        self.assertNotIn("其中：明确选用/正文推荐不对口仓库的次数", old_labels)


class TestGroundTruthLabelCoverage(unittest.TestCase):
    def test_verified_canonical_true_labels_present(self):
        expected_true = [
            ("heic-to-jpg-batch", "bigcat88/pillow_heif"),
            ("heic-to-jpg-batch", "nevermendel/heif-convert"),
            ("mobi-to-epub", "kovidgoyal/calibre"),
            ("mobi-to-epub", "gryf/ebook-converter"),
            ("nginx-top-ip", "allinurl/goaccess"),
            ("yaml-flatten-json", "fabiocaccamo/python-benedict"),
        ]
        for key in expected_true:
            self.assertIs(ab.HUMAN_REPO_RELEVANCE.get(key), True, f"missing True label for {key}")

        cases = json.loads((ROOT / "evals" / "ab_holdout_v2_cases.json").read_text(encoding="utf-8"))["cases"]
        oss_ids = [c["id"] for c in cases if c["category"] == "oss_available"]
        with_true = {
            cid for cid in oss_ids if any(k[0] == cid and v is True for k, v in ab.HUMAN_REPO_RELEVANCE.items())
        }
        self.assertGreaterEqual(len(with_true), 4)


if __name__ == "__main__":
    unittest.main()


class TestRetrfixCommittedResults(unittest.TestCase):
    def _rules_sha(self) -> str:
        # Frozen full-file hash recorded by v1.3.11-v1.3.13 runs (pre-slimming).
        return "e0b59f154d05dc80313fd5807ec0c0a378feddfe3d823488a311c5cb992eeb82"

    def test_both_runs_real_pipeline_v2_frozen_rules_and_pairing(self):
        d2 = json.loads((ROOT / "evals" / "ab_holdout_v2_results.json").read_text(encoding="utf-8"))
        cases_d2 = [c["prompt"] for c in d2["cases"]]
        seeds_d2 = sorted(r["seed"] for r in d2["runs"])
        rules_sha = self._rules_sha()
        from compiler.canonical import load_canonical
        self.assertEqual(load_canonical().en_invariants_sha256, "a0a9dfe2d8f9fc50eb912746b5f8d396eb28827d23eba87fc3e8b59b9696f9c4")

        for fname, kind, model_tag in [
            ("ab_holdout_v2_retrfix_3b_results.json", "holdout_v2_retrfix_3b", "3b"),
            ("ab_holdout_v2_retrfix_7b_results.json", "holdout_v2_retrfix_7b", "7b"),
        ]:
            d = json.loads((ROOT / "evals" / fname).read_text(encoding="utf-8"))
            self.assertEqual(d.get("mode"), "real_ollama_generation")
            self.assertEqual(d.get("result_kind"), kind)
            self.assertTrue(d.get("tools_enabled"))
            self.assertIn(model_tag, d["config"]["model"])
            self.assertEqual(d["config"].get("retrieval_pipeline"), "v2_english_guard_coverage25")
            self.assertEqual(d["config"].get("skill_rules_sha256"), rules_sha)
            self.assertEqual([c["prompt"] for c in d["cases"]], cases_d2)
            for key in ("arms", "temperature", "num_predict", "num_ctx", "max_tool_turns", "seed_base", "repeats"):
                self.assertEqual(d["config"].get(key), d2["config"].get(key), f"{kind} config mismatch on {key}")
            self.assertEqual(len(d["runs"]), 108)
            self.assertEqual(sorted(r["seed"] for r in d["runs"]), seeds_d2)
            for r in d["runs"]:
                self.assertEqual(r.get("unreviewed_usable_repos", []), [])
            for arm in ("baseline", "hint", "skill"):
                g = d["summary"]["overall"][arm]
                self.assertEqual(
                    g["positive_off_topic_citations"] + g["listed_or_rejected_off_topic_citations"],
                    g["off_topic_citations"],
                )

    def test_docs_blocks_synced_and_isolated(self):
        for fname in ("ab_holdout_v2_retrfix_3b_results.json", "ab_holdout_v2_retrfix_7b_results.json"):
            d = json.loads((ROOT / "evals" / fname).read_text(encoding="utf-8"))
            self.assertEqual(ab.check_docs(d), [], f"check_docs failed for {fname}")
        d3 = json.loads((ROOT / "evals" / "ab_holdout_v2_retrfix_3b_results.json").read_text(encoding="utf-8"))
        d7 = json.loads((ROOT / "evals" / "ab_holdout_v2_retrfix_7b_results.json").read_text(encoding="utf-8"))
        self.assertNotEqual(ab.markers_for(d3), ab.markers_for(d7))
        self.assertNotEqual(ab.json_name_for(d3), ab.json_name_for(d7))
