"""Unit tests for QUICK_PROMPT.md and quick arm harness support."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts import ab_eval as ab
from server.research import ZH_EN_HINTS

ROOT = Path(__file__).resolve().parents[1]


class TestQuickPromptAsset(unittest.TestCase):
    def test_quick_prompt_text_hygiene(self):
        text = ab.load_quick_prompt()
        self.assertTrue(text.isascii())
        self.assertNotIn("---", text)
        wc = len(text.split())
        self.assertGreaterEqual(wc, 80)
        self.assertLessEqual(wc, 120)
        self.assertIn("owner/repo", text)
        self.assertIn("never ask the user for keywords", text)
        self.assertIn("runnable", text)

    def test_fresh_holdout_cases_clean_and_disjoint(self):
        raw = json.loads((ROOT / "evals" / "quick_holdout_cases.json").read_text(encoding="utf-8"))
        cases = raw["cases"]
        self.assertEqual(len(cases), 6)
        self.assertEqual(sum(1 for c in cases if c["category"] == "oss_available"), 4)
        self.assertEqual(sum(1 for c in cases if c["category"] == "private_or_custom"), 2)
        old_ids, old_prompts = set(), set()
        for fn in ("ab_cases.json", "ab_holdout_cases.json", "ab_holdout_v2_cases.json"):
            for oc in json.loads((ROOT / "evals" / fn).read_text(encoding="utf-8"))["cases"]:
                old_ids.add(oc["id"])
                old_prompts.add(oc["prompt"])
        for c in cases:
            self.assertNotIn(c["id"], old_ids)
            self.assertNotIn(c["prompt"], old_prompts)
            self.assertNotIn("\x00", c["prompt"])
            for k in ZH_EN_HINTS:
                self.assertNotIn(k, c["prompt"], f"{c['id']} leaks ZH_EN_HINTS {k}")

    def test_result_kinds_isolated(self):
        kinds = ["holdout_v2_quick_3b", "holdout_v2_quick_7b", "quick_holdout_3b", "quick_holdout_7b"]
        fake = [{"result_kind": k} for k in kinds]
        self.assertEqual(len({ab.json_name_for(f) for f in fake}), 4)
        self.assertEqual(len({ab.report_name_for(f) for f in fake}), 4)
        self.assertEqual(len({ab.div_id_for(f) for f in fake}), 4)

    def test_main_mock_supports_quick_arm_and_renderers(self):
        with tempfile.TemporaryDirectory() as tmp:
            for arms in ("baseline,hint,quick", "baseline,hint,quick,skill"):
                out = Path(tmp) / f"{arms.replace(',', '_')}.json"
                rc = ab.main([
                    "--mock", "--with-tools", "--arms", arms,
                    "--cases", str(ROOT / "evals" / "quick_holdout_cases.json"),
                    "--out", str(out),
                ])
                self.assertEqual(rc, 0)
                d = json.loads(out.read_text(encoding="utf-8"))
                expected_arms = arms.split(",")
                self.assertEqual(d["config"]["arms"], expected_arms)
                self.assertIn("quick", d["summary"]["overall"])
                html_block = ab.render_html_table(d)
                self.assertIn("官方精简提示", html_block)
                md_block = ab.markdown_block_for(d)
                self.assertIn("b / h / q", md_block)


class TestQuickPromptCommittedResults(unittest.TestCase):
    def test_four_runs_frozen_hashes_pairing_reviewed_and_docs_synced(self):
        import hashlib

        q_sha = hashlib.sha256(ab.load_quick_prompt().encode("utf-8")).hexdigest()
        # Historical runs used frozen v1.3.13 full-file rules hash; v1.3.15 slimmed non-invariant prose only.
        rules_sha = "e0b59f154d05dc80313fd5807ec0c0a378feddfe3d823488a311c5cb992eeb82"
        from compiler.canonical import load_canonical
        self.assertEqual(load_canonical().en_invariants_sha256, "a0a9dfe2d8f9fc50eb912746b5f8d396eb28827d23eba87fc3e8b59b9696f9c4")

        for fname, kind, tag, expected_arms, total_runs, cases_rel in [
            ("ab_holdout_v2_quick_3b_results.json", "holdout_v2_quick_3b", "3b", ["baseline", "hint", "quick", "skill"], 144, "ab_holdout_v2_cases.json"),
            ("ab_holdout_v2_quick_7b_results.json", "holdout_v2_quick_7b", "7b", ["baseline", "hint", "quick", "skill"], 144, "ab_holdout_v2_cases.json"),
            ("ab_quick_holdout_3b_results.json", "quick_holdout_3b", "3b", ["baseline", "hint", "quick"], 54, "quick_holdout_cases.json"),
            ("ab_quick_holdout_7b_results.json", "quick_holdout_7b", "7b", ["baseline", "hint", "quick"], 54, "quick_holdout_cases.json"),
        ]:
            d = json.loads((ROOT / "evals" / fname).read_text(encoding="utf-8"))
            self.assertEqual(d["mode"], "real_ollama_generation")
            self.assertEqual(d["result_kind"], kind)
            self.assertIn(tag, d["config"]["model"])
            self.assertEqual(d["config"]["arms"], expected_arms)
            self.assertEqual(len(d["runs"]), total_runs)
            self.assertEqual(d["config"].get("quick_prompt_sha256"), q_sha)
            self.assertEqual(d["config"].get("skill_rules_sha256"), rules_sha)
            self.assertIsInstance(d["config"]["quick_injection_tokens"], int)
            cases_expected = json.loads((ROOT / "evals" / cases_rel).read_text(encoding="utf-8"))["cases"]
            self.assertEqual([c["prompt"] for c in d["cases"]], [c["prompt"] for c in cases_expected])
            for r in d["runs"]:
                self.assertEqual(r.get("unreviewed_usable_repos", []), [])
            for arm in expected_arms:
                g = d["summary"]["overall"][arm]
                self.assertIn("oss_positive_relevant_repo_run_pct", g)
            self.assertEqual(ab.check_docs(d), [], f"docs not synced for {kind}")

    def test_quick_prompt_token_cost_below_skill(self):
        for fname in ("ab_holdout_v2_quick_3b_results.json", "ab_holdout_v2_quick_7b_results.json"):
            d = json.loads((ROOT / "evals" / fname).read_text(encoding="utf-8"))
            cfg = d["config"]
            self.assertLess(cfg["quick_injection_tokens"], cfg["skill_injection_tokens"])
            self.assertLess(cfg["hint_injection_tokens"], cfg["quick_injection_tokens"])


if __name__ == "__main__":
    unittest.main()
