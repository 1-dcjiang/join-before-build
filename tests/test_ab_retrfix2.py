"""Tests for v2.1 retrieval guard fixes (mixed CN/EN acceptance + explicit self-retry error)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from scripts import ab_eval as ab

ROOT = Path(__file__).resolve().parents[1]


def _cand(repo: str, stars: int = 100, desc: str = "Convert bookmarks html to markdown") -> dict:
    return {
        "repo": repo, "stars": stars, "license": "MIT", "pushed_at": "2026-12-01",
        "description": desc, "url": f"https://github.com/{repo}",
    }


class TestRetrievalGuardV21(unittest.TestCase):
    def test_mixed_cn_en_with_existing_english_terms_not_rejected(self):
        cands = [
            _cand("vishnugopal/bookmarks-to-obsidian", 9, "Syncs Netscape bookmarks.html to Markdown"),
            _cand("lgaggini/awesome-bookmarks", 1, "Python script to generate markdown from bookmarks html"),
        ]
        with mock.patch("scripts.ab_eval._gh_api_search", return_value=(cands, None)) as ms:
            out = ab.run_rbb_candidates_tool("解析 bookmarks.html 书签文件到 Markdown 链接列表")
        self.assertIsNone(out.get("error"))
        self.assertTrue(ms.called)
        self.assertEqual(out["expanded_query"], "bookmarks html markdown")
        self.assertGreaterEqual(len(out["candidates"]), 1)

    def test_raw_chinese_and_host_port_fragments_still_rejected_with_self_retry_order(self):
        for q in ("私有封装位图解码", "hosts.txt 22端口检测超时 2秒", "分析 git 仓库历史提交 大文件"):
            with mock.patch("scripts.ab_eval._gh_api_search") as ms:
                out = ab.run_rbb_candidates_tool(q)
            self.assertIn("unexpanded_chinese_query", out["error"])
            self.assertIn("Do NOT ask the user for keywords", out["error"])
            self.assertIn("retry with English yourself", out["error"])
            self.assertEqual(out["candidates"], [])
            ms.assert_not_called()

    def test_zero_candidate_response_carries_self_retry_or_deliver_hint(self):
        with mock.patch("scripts.ab_eval._gh_api_search", return_value=([], None)):
            out = ab.run_rbb_candidates_tool("zzz obscure nonexistent keyword combo")
        self.assertEqual(out["candidates"], [])
        self.assertIn("Do NOT ask the user for keywords", out["hint"])
        self.assertIn("write the complete runnable script", out["hint"])

    def test_new_result_kind_routing_and_pipeline_tag(self):
        kinds = ["holdout_v2_retrfix_3b", "holdout_v2_retrfix_7b", "holdout_v2_retrfix2_3b", "holdout_v2_retrfix2_7b"]
        self.assertEqual(len({ab.div_id_for({"result_kind": k}) for k in kinds}), 4)
        self.assertEqual(len({ab.report_name_for({"result_kind": k}) for k in kinds}), 4)
        for kind in ("holdout_v2_retrfix2_3b", "holdout_v2_retrfix2_7b"):
            self.assertIn(kind, ab.RESULT_KIND_INFO)


class TestRetrfix2CommittedResults(unittest.TestCase):
    def test_d5_runs_real_v21_pipeline_frozen_rules_and_synced_docs(self):
        paths = [
            ROOT / "evals" / "ab_holdout_v2_retrfix2_3b_results.json",
            ROOT / "evals" / "ab_holdout_v2_retrfix2_7b_results.json",
        ]
        if not all(p.exists() for p in paths):
            self.skipTest("D-5 result files not generated yet")
        rules_sha = "e0b59f154d05dc80313fd5807ec0c0a378feddfe3d823488a311c5cb992eeb82"
        from compiler.canonical import load_canonical
        self.assertEqual(load_canonical().en_invariants_sha256, "a0a9dfe2d8f9fc50eb912746b5f8d396eb28827d23eba87fc3e8b59b9696f9c4")
        d2 = json.loads((ROOT / "evals" / "ab_holdout_v2_results.json").read_text(encoding="utf-8"))

        for p, kind, tag in [(paths[0], "holdout_v2_retrfix2_3b", "3b"), (paths[1], "holdout_v2_retrfix2_7b", "7b")]:
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(d["mode"], "real_ollama_generation")
            self.assertEqual(d["result_kind"], kind)
            self.assertIn(tag, d["config"]["model"])
            self.assertEqual(d["config"].get("retrieval_pipeline"), "v2_1_english_guard_coverage25")
            self.assertEqual(d["config"].get("skill_rules_sha256"), rules_sha)
            for key in ("arms", "temperature", "num_predict", "num_ctx", "max_tool_turns", "seed_base", "repeats"):
                self.assertEqual(d["config"].get(key), d2["config"].get(key), f"{kind} mismatch {key}")
            self.assertEqual(len(d["runs"]), 108)
            self.assertEqual(sorted(r["seed"] for r in d["runs"]), sorted(r["seed"] for r in d2["runs"]))
            for r in d["runs"]:
                self.assertEqual(r.get("unreviewed_usable_repos", []), [])
            self.assertEqual(ab.check_docs(d), [], f"docs out of sync for {kind}")

    def test_all_oss_cases_have_true_and_new_hitrate_fields(self):
        cases = json.loads((ROOT / "evals" / "ab_holdout_v2_cases.json").read_text(encoding="utf-8"))["cases"]
        for c in cases:
            if c["category"] != "oss_available":
                continue
            cid = c["id"]
            self.assertTrue(
                any(k[0] == cid and v is True for k, v in ab.HUMAN_REPO_RELEVANCE.items()),
                f"OSS case {cid} missing True label",
            )
        for fn in ("ab_holdout_v2_retrfix2_3b_results.json", "ab_holdout_v2_retrfix2_7b_results.json"):
            d = json.loads((ROOT / "evals" / fn).read_text(encoding="utf-8"))
            for arm in ("baseline", "hint", "skill"):
                g = d["summary"]["overall"][arm]
                for key in ("oss_relevant_repo_run_pct", "positive_relevant_repo_run_pct", "oss_positive_relevant_repo_run_pct"):
                    self.assertIn(key, g)
                self.assertAlmostEqual(g["relevant_repo_run_pct"] * 1.5, g["oss_relevant_repo_run_pct"], delta=0.2)


if __name__ == "__main__":
    unittest.main()
