"""Regression tests for v1.3.10 fit-gate rules and Experiment D (adapt + holdout_v2) results."""

from __future__ import annotations

import hashlib
import json
import re
import unittest
from pathlib import Path

from scripts import ab_compare, ab_eval as ab
from server.research import ZH_EN_HINTS

ROOT = Path(__file__).resolve().parents[1]


class TestRound2CasesAndResultsIntegrity(unittest.TestCase):
    def test_holdout_v2_case_hygiene(self):
        v2 = json.loads((ROOT / "evals" / "ab_holdout_v2_cases.json").read_text(encoding="utf-8"))["cases"]
        self.assertEqual(len(v2), 12)
        self.assertEqual(sum(1 for c in v2 if c["category"] == "oss_available"), 8)
        self.assertEqual(sum(1 for c in v2 if c["category"] == "private_or_custom"), 4)
        old = json.loads((ROOT / "evals" / "ab_cases.json").read_text(encoding="utf-8"))["cases"]
        h1 = json.loads((ROOT / "evals" / "ab_holdout_cases.json").read_text(encoding="utf-8"))["cases"]
        old_ids = {c["id"] for c in old + h1}
        old_prompts = {c["prompt"] for c in old + h1}
        for c in v2:
            self.assertNotIn(c["id"], old_ids)
            self.assertNotIn(c["prompt"], old_prompts)
            for key in ZH_EN_HINTS:
                self.assertNotIn(key, c["prompt"], f"{c['id']} leaked ZH_EN_HINTS key {key}")

    def test_result_kind_routes_to_distinct_files_and_markers(self):
        adapt_m = ab.markers_for({"result_kind": "adapt"})
        v2_m = ab.markers_for({"result_kind": "holdout_v2"})
        self.assertNotEqual(adapt_m, v2_m)
        self.assertEqual(ab.report_name_for({"result_kind": "adapt"}), "ab_adapt_report.md")
        self.assertEqual(ab.json_name_for({"result_kind": "holdout_v2"}), "ab_holdout_v2_results.json")
        self.assertEqual(ab.div_id_for({"result_kind": "adapt"}), "ab-adapt-results")
        self.assertEqual(ab.div_id_for({"result_kind": "holdout_v2"}), "ab-holdout-v2-results")

    def test_committed_round2_runs_real_same_skill_hash_reviewed_and_docs_synced(self):
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        # Post-run release bumps only change the frontmatter version line; prove rules text is frozen
        # by restoring version: 1.3.10 and matching the historical full-file SHA-256 recorded in runs.
        skill_text_v1310 = re.sub(r"(?m)^version:\s*[^\s#]+", "version: 1.3.10", skill_text, count=1)
        skill_sha_v1310 = hashlib.sha256(skill_text_v1310.encode("utf-8")).hexdigest()

        adapt = json.loads((ROOT / "evals" / "ab_adapt_results.json").read_text(encoding="utf-8"))
        self.assertEqual(adapt.get("mode"), "real_ollama_generation")
        self.assertEqual(adapt.get("result_kind"), "adapt")
        self.assertFalse(adapt.get("holdout"), "adapt set must not masquerade as untouched holdout")
        self.assertEqual(adapt["config"].get("arms"), ["baseline", "skill"])
        self.assertEqual(len(adapt["runs"]), 72)
        self.assertEqual(adapt["config"].get("skill_version"), "1.3.10")
        self.assertEqual(adapt["config"].get("skill_sha256"), skill_sha_v1310, "adapt rules text differs from shipped SKILL.md beyond version line")

        v2 = json.loads((ROOT / "evals" / "ab_holdout_v2_results.json").read_text(encoding="utf-8"))
        self.assertEqual(v2.get("mode"), "real_ollama_generation")
        self.assertEqual(v2.get("result_kind"), "holdout_v2")
        self.assertEqual(v2["config"].get("arms"), ["baseline", "hint", "skill"])
        self.assertEqual(len(v2["runs"]), 108)
        self.assertEqual(v2["config"].get("skill_version"), "1.3.10")
        self.assertEqual(v2["config"].get("skill_sha256"), skill_sha_v1310, "v2 rules text differs from shipped SKILL.md beyond version line")

        for d in (adapt, v2):
            for r in d["runs"]:
                self.assertEqual(
                    r.get("unreviewed_usable_repos", []), [],
                    f"unreviewed usable repo left in {d['result_kind']} {r['case_id']}",
                )

        for fname in ("ab_holdout_v2_results.json",):
            payload = json.loads((ROOT / "evals" / fname).read_text(encoding="utf-8"))
            self.assertEqual(ab.check_docs(payload), [], f"check_docs failed for {fname}")

        old_c = json.loads((ROOT / "evals" / "ab_holdout_results.json").read_text(encoding="utf-8"))
        self.assertEqual(
            ab_compare.check_compare_docs(old_c, adapt),
            [],
            "AB_COMPARE blocks out of sync with ab_compare renderer",
        )


class TestAbCompareDataDrivenNarrative(unittest.TestCase):
    def _arm(self, *, rel: float, off: int, tools_pct: float = 50.0, delivered: float = 50.0, tok: float = 1000.0):
        return {
            "relevant_repo_run_pct": rel, "tool_used_pct": tools_pct, "off_topic_citations": off,
            "mean_code_lines": 20.0, "mean_prompt_tokens": tok, "mean_completion_tokens": 100.0,
            "mean_total_tokens": tok + 100.0, "mean_latency_s": 4.0, "truncated_runs": 0, "runs": 6,
            "delivered_proxy_pct": delivered, "nonexistent_citations": 1,
        }

    def test_no_hardcoded_downward_conclusion_when_metrics_improve(self):
        b = self._arm(rel=5.0, off=1, tools_pct=40.0)
        s_old = self._arm(rel=5.6, off=32, tools_pct=91.7, delivered=44.4, tok=13000.0)
        s_new = self._arm(rel=25.0, off=8, tools_pct=95.0, delivered=60.0, tok=12000.0)
        old = {
            "skill_version": "1.3.9",
            "config": {"model": "m", "temperature": 0.4, "num_predict": 768, "repeats": 3},
            "summary": {"overall": {"baseline": b, "skill": s_old}, "per_case": []},
            "runs": [],
        }
        new = {
            "skill_version": "1.3.10",
            "tools_enabled": True,
            "config": {"model": "m", "temperature": 0.4, "num_predict": 768, "repeats": 3, "num_ctx": 12288, "seed_base": 1},
            "summary": {"overall": {"baseline": b, "skill": s_new}, "per_case": []},
            "runs": [],
        }
        md = ab_compare.render_comparison(old, new)
        self.assertIn("5.6% → 25.0%，改善", md)
        self.assertIn("32 → 8，改善", md)
        self.assertIn("44.4% → 60.0%，改善", md)
        self.assertNotIn("防循环/截断", md)
        self.assertNotIn("对口仓库命中下降", md)

    def test_regression_direction_labeled_as_worse(self):
        b = self._arm(rel=5.0, off=1)
        s_old = self._arm(rel=10.0, off=5, delivered=60.0)
        s_new = self._arm(rel=2.0, off=20, delivered=30.0)
        old = {
            "skill_version": "1.3.10", "config": {"model": "m", "repeats": 3, "temperature": 0.4, "num_predict": 768},
            "summary": {"overall": {"baseline": b, "skill": s_old}, "per_case": []}, "runs": [],
        }
        new = {
            "skill_version": "1.3.11", "config": {"model": "m", "repeats": 3, "temperature": 0.4, "num_predict": 768},
            "summary": {"overall": {"baseline": b, "skill": s_new}, "per_case": []}, "runs": [],
        }
        md = ab_compare.render_comparison(old, new)
        self.assertIn("10.0% → 2.0%，变差", md)
        self.assertIn("5 → 20，变差", md)
        self.assertIn("60.0% → 30.0%，变差", md)


if __name__ == "__main__":
    unittest.main()
