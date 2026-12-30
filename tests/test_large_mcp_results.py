"""Integrity and docs-sync tests for Experiment D-8 (real large-model MCP runs)."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import render_large_mcp_docs as rmd  # noqa: E402
from scripts import ab_eval  # noqa: E402

EXPECTED_SKILL_SHA_V1315 = "4e19460f3dd4c5d9261365c5313e3db722ea4c1009ddbee8a004d55498483c23"


class TestLargeMcpCommittedResults(unittest.TestCase):
    def test_d8a_real_mcp_runs_reviewed_and_frozen(self):
        d = json.loads((ROOT / "evals" / "ab_large_mcp_k2d8_results.json").read_text(encoding="utf-8"))
        self.assertEqual(d["mode"], "real_openai_mcp_generation")
        self.assertTrue(d["tools_enabled"])
        cfg = d["config"]
        self.assertEqual(cfg["model"], "k2d8-preview")
        self.assertEqual(cfg["backend"], "openai_compatible_chat_completions_with_mcp_stdio")
        self.assertEqual(cfg["mcp_server_command"], "python -m mcp.server")
        self.assertEqual(cfg["mcp_tools_exposed"], ["rbb_candidates", "rbb_verdict", "rbb_audit"])
        self.assertEqual(cfg["arms"], ["baseline", "hint", "quick", "skill"])
        self.assertEqual(cfg["max_tool_turns"], 4)
        self.assertEqual(cfg["temperature"], 1)
        self.assertEqual(cfg["skill_version"], "1.3.15")
        self.assertEqual(cfg["quick_prompt_sha256"], hashlib.sha256(ab_eval.load_quick_prompt().encode("utf-8")).hexdigest())
        # Recorded SKILL.md SHA must match the slimmed v1.3.15 rules used for the run.
        self.assertEqual(cfg["skill_sha256"], EXPECTED_SKILL_SHA_V1315)
        self.assertEqual(len(d["runs"]), 144)
        self.assertEqual(d["summary"]["overall"]["baseline"]["runs"], 36)
        self.assertEqual(sum(len(r["unreviewed_usable_repos"]) for r in d["runs"]), 0)
        # MCP transport vs tool accounting sanity
        for r in d["runs"]:
            self.assertEqual(r["tool_used"], bool(r["tool_calls"]))
            self.assertIn("response_text", r)
        self.assertEqual(d["summary"]["overall"]["baseline"]["tool_used_pct"], 11.1)

    def test_d8b_sample_out_real_mcp_runs_reviewed_and_frozen(self):
        p = ROOT / "evals" / "ab_large_mcp_k2d8_holdout_results.json"
        self.assertTrue(p.is_file(), "missing D-8b result file")
        d = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(d["mode"], "real_openai_mcp_generation")
        self.assertEqual(d["config"]["model"], "k2d8-preview")
        self.assertEqual(d["config"]["arms"], ["baseline", "hint", "quick", "skill"])
        self.assertEqual(len(d["runs"]), 72)
        self.assertEqual(len(d["cases"]), 6)
        self.assertEqual(sum(len(r["unreviewed_usable_repos"]) for r in d["runs"]), 0)

    def test_d8_docs_blocks_synced(self):
        self.assertEqual(rmd.check_docs(), [])


if __name__ == "__main__":
    unittest.main()
