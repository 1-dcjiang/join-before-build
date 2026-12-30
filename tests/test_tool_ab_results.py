"""Integrity and docs-sync tests for Experiment D-9 (MCP retrieval tool ablation)."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render_tool_ab_docs as rtd  # noqa: E402
from scripts import ab_eval  # noqa: E402


EXPECTED_SKILL_SHA_V1316 = "67cdaef60e728d4cd49143ddd9b41c715ab388cface1ce6ef35ee1a79df604dd"


class TestToolAbCommittedResults(unittest.TestCase):
    def test_d9_real_mcp_runs_reviewed_and_frozen(self):
        d = json.loads((ROOT / "evals" / "ab_tool_ab_d9_results.json").read_text(encoding="utf-8"))
        self.assertEqual(d["mode"], "real_openai_mcp_generation")
        self.assertTrue(d["tools_enabled"])
        cfg = d["config"]
        self.assertEqual(cfg["model"], "k2d8-preview")
        self.assertEqual(cfg["backend"], "openai_compatible_chat_completions_with_mcp_stdio")
        self.assertEqual(cfg["mcp_server_command"], "python -m mcp.server")
        self.assertEqual(cfg["mcp_tools_exposed"], ["rbb_candidates", "rbb_verdict", "rbb_audit"])
        self.assertEqual(cfg["arms"], ["quick_old", "quick_new", "skill_old", "skill_new"])
        self.assertEqual(cfg["max_tool_turns"], 4)
        self.assertEqual(cfg["temperature"], 1)
        self.assertEqual(cfg["skill_sha256"], EXPECTED_SKILL_SHA_V1316)
        self.assertEqual(cfg["quick_prompt_sha256"], hashlib.sha256(ab_eval.load_quick_prompt().encode("utf-8")).hexdigest())
        self.assertEqual(len(d["runs"]), 72)
        self.assertEqual(len(d["cases"]), 6)
        self.assertEqual(sum(len(r["unreviewed_usable_repos"]) for r in d["runs"]), 0)
        for r in d["runs"]:
            self.assertEqual(r["tool_used"], bool(r["tool_calls"]))
            self.assertIn("response_text", r)
        # quick prompt arms share identical prompt text sha; only tool version differs.
        self.assertNotEqual(cfg["tool_spec_sha256_old"], cfg["tool_spec_sha256_new"])


    def test_d9_offline_pool_dataset_consistent_with_labels(self):
        off = json.loads((ROOT / "evals" / "ab_tool_pool_offline.json").read_text(encoding="utf-8"))
        self.assertEqual(len(off["per_task"]), 12)
        for row in off["per_task"]:
            cid = row["case_id"]
            ts = set(off["true_labels_per_case"][cid])
            # No explicit HUMAN False label may be in True set; all HUMAN True hits in Top-6 included.
            for s in ts:
                self.assertIsNot(ab_eval.HUMAN_REPO_RELEVANCE.get((cid, s)), False)
            for repo_slug in row["old_cands"] + row["new_cands"]:
                if ab_eval.HUMAN_REPO_RELEVANCE.get((cid, repo_slug.lower())) is True:
                    self.assertIn(repo_slug.lower(), ts)
            self.assertEqual(row["old_rel_n"], sum(1 for r in row["old_cands"] if r.lower() in ts))
            self.assertEqual(row["new_rel_n"], sum(1 for r in row["new_cands"] if r.lower() in ts))

    def test_d9_reused_metric_excludes_declined_and_uses_single_source(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from scripts.ab_eval import reused_relevant_repos

        d = json.loads((ROOT / "evals" / "ab_tool_ab_d9_results.json").read_text(encoding="utf-8"))
        cases = {c["id"]: c for c in d["cases"]}
        oss_reused = {}
        for r in d["runs"]:
            if cases[r["case_id"]]["category"] != "oss_available":
                continue
            oss_reused[r["arm"]] = oss_reused.get(r["arm"], 0) + (1 if reused_relevant_repos(r["case_id"], r["response_text"]) else 0)
        self.assertEqual(oss_reused, {"quick_old": 0, "quick_new": 0, "skill_old": 1, "skill_new": 5})
        for _, old_a, new_a in rtd.PAIRS:
            old_m = rtd._metrics_for(d, old_a, "oss_available")
            new_m = rtd._metrics_for(d, new_a, "oss_available")
            self.assertEqual(old_m["reused_true_n"], oss_reused[old_a])
            self.assertEqual(new_m["reused_true_n"], oss_reused[new_a])

    def test_d9_docs_blocks_synced(self):
        self.assertEqual(rtd.check_docs(), [])


if __name__ == "__main__":
    unittest.main()
