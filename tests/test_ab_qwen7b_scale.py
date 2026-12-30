"""Cross-model scale check tests: qwen2.5:3b vs qwen2.5:7b on the frozen Experiment D-2 set."""

from __future__ import annotations

import hashlib
import json
import re
import unittest
from pathlib import Path

from scripts import ab_eval as ab

ROOT = Path(__file__).resolve().parents[1]


def _rules_sha(text: str) -> str:
    norm = re.sub(r"(?m)^version:\s*[^\s#]+", "version: __NORMALIZED__", text)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


class TestQwen7BScaleRunIntegrity(unittest.TestCase):
    def test_same_skill_prompts_seeds_and_params_and_reviewed(self):
        d3 = json.loads((ROOT / "evals" / "ab_holdout_v2_results.json").read_text(encoding="utf-8"))
        d7 = json.loads((ROOT / "evals" / "ab_holdout_v2_qwen7b_results.json").read_text(encoding="utf-8"))

        self.assertEqual(d7.get("mode"), "real_ollama_generation")
        self.assertEqual(d7.get("result_kind"), "holdout_v2_qwen7b")
        self.assertIn("qwen2.5:7b", d7["config"]["model"])
        self.assertIn("3b", d3["config"]["model"])

        # Entire SKILL.md bytes were identical between the two model runs.
        self.assertEqual(d7["config"]["skill_sha256"], d3["config"]["skill_sha256"])
        # Historical runs share frozen v1.3.13 full-file hash; v1.3.15 slimmed non-invariant prose only.
        self.assertEqual(d7["config"]["skill_rules_sha256"], "e0b59f154d05dc80313fd5807ec0c0a378feddfe3d823488a311c5cb992eeb82")
        from compiler.canonical import load_canonical
        self.assertEqual(load_canonical().en_invariants_sha256, "a0a9dfe2d8f9fc50eb912746b5f8d396eb28827d23eba87fc3e8b59b9696f9c4")

        self.assertEqual([c["prompt"] for c in d7["cases"]], [c["prompt"] for c in d3["cases"]])
        self.assertEqual(d7["config"]["arms"], ["baseline", "hint", "skill"])
        for key in ("temperature", "num_predict", "num_ctx", "max_tool_turns", "seed_base", "repeats"):
            self.assertEqual(d7["config"][key], d3["config"][key], f"param {key} differs between 3b and 7b")

        self.assertEqual(len(d7["runs"]), 108)
        s3 = {(r["case_id"], r["repeat"], r["arm"]): r["seed"] for r in d3["runs"]}
        s7 = {(r["case_id"], r["repeat"], r["arm"]): r["seed"] for r in d7["runs"]}
        self.assertEqual(s3, s7)
        for r in d7["runs"]:
            self.assertEqual(r.get("unreviewed_usable_repos", []), [])

    def test_qwen7b_docs_block_synced(self):
        d7 = json.loads((ROOT / "evals" / "ab_holdout_v2_qwen7b_results.json").read_text(encoding="utf-8"))
        self.assertEqual(ab.check_docs(d7), [])
        self.assertEqual(ab.markers_for(d7), ("<!-- RBB:AB_HOLDOUT_V2_QWEN7B:BEGIN -->", "<!-- RBB:AB_HOLDOUT_V2_QWEN7B:END -->"))
        self.assertEqual(ab.json_name_for(d7), "ab_holdout_v2_qwen7b_results.json")


if __name__ == "__main__":
    unittest.main()
