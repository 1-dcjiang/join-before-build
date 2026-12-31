"""Offline regression tests for v1.3.23 review Issues #13 & #14 (eval checksum + dynamic renderer)."""

from __future__ import annotations

import argparse
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import ab_tool_backend_eval, render_tool_ab_docs

ROOT = Path(__file__).resolve().parents[1]


class _FakeMcpClient:
    def list_tools(self):
        return [
            {"name": "rbb_candidates", "description": "search", "inputSchema": {"type": "object", "properties": {}}},
            {"name": "rbb_verdict", "description": "verdict", "inputSchema": {"type": "object", "properties": {}}},
            {"name": "rbb_audit", "description": "audit", "inputSchema": {"type": "object", "properties": {}}},
        ]

    def close(self):
        pass


class TestV1323EvalIntegrityAndRenderer(unittest.TestCase):
    def test_issue13_generation_writes_response_texts_sha256_and_blocks_pre_rescore_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cases_path = tmp / "cases.json"
            cases_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "csv-into-sqlite",
                            "label": "CSV into SQLite",
                            "category": "oss_available",
                            "prompt": "Import a CSV into SQLite",
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            out_path = tmp / "gen_out.json"
            args = argparse.Namespace(
                old_root=str(ROOT),
                new_root=str(ROOT),
                cases=str(cases_path),
                out=str(out_path),
                repeats=1,
                limit_cases=1,
                workers=1,
                model="mock-model",
                api_key_env="MOCK_TEST_API_KEY",
                shuffle_seed=20261230,
                version_label="1.3.23",
                note="unit test",
                resume=False,
                rescore=False,
            )

            def fake_call_openai(**_kwargs):
                return {
                    "content": "Reused: none fit (2 results checked)\nChange: stdlib script\nRisk: low\n\n```python\nprint('ok')\n```",
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "latency_s": 0.2,
                    "done_reason": "stop",
                    "tool_calls": [],
                    "http_retries": 0,
                    "thinking_chars": 0,
                }

            fake_client = _FakeMcpClient()
            with (
                mock.patch.dict(os.environ, {"MOCK_TEST_API_KEY": "fake-key"}, clear=False),
                mock.patch.object(ab_tool_backend_eval, "_pooled_client", return_value=fake_client),
                mock.patch.object(ab_tool_backend_eval, "_close_all_clients"),
                mock.patch.object(ab_tool_backend_eval.m, "McpStdioClient", return_value=fake_client),
                mock.patch.object(ab_tool_backend_eval.m, "call_openai_mcp", side_effect=fake_call_openai),
            ):
                rc = ab_tool_backend_eval.run_generation(args)

            self.assertEqual(rc, 0)
            saved = json.loads(out_path.read_text(encoding="utf-8"))
            sha = saved["config"].get("response_texts_sha256")
            self.assertIsInstance(sha, str)
            self.assertEqual(len(sha), 64)
            self.assertEqual(sha, ab_tool_backend_eval.compute_response_texts_sha256(saved["runs"]))

            # Untampered first rescore succeeds.
            rescored = ab_tool_backend_eval.rescore_d9_file(out_path)
            self.assertEqual(rescored["config"]["response_texts_sha256"], sha)

            # Tampering before rescore is immediately caught and rejected.
            tampered = json.loads(out_path.read_text(encoding="utf-8"))
            tampered["runs"][0]["response_text"] += "\nTampered before rescore."
            out_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError):
                ab_tool_backend_eval.rescore_d9_file(out_path)

    def test_issue14_renderer_computes_conclusions_and_repos_from_data(self):
        d = render_tool_ab_docs._load(render_tool_ab_docs.RESULT_FILE)
        # Frozen docs remain synced.
        self.assertEqual(render_tool_ab_docs.check_docs(), [])

        # Mutate dataset: drop all skill_new positive picks so new_lo <= old_hi and no mustakimali/csvtosqlite is reused.
        mutated = copy.deepcopy(d)
        mutated["config"]["model"] = "alt-test-model"
        cases = {c["id"]: c for c in mutated["cases"]}
        for r in mutated["runs"]:
            if cases[r["case_id"]]["category"] == "oss_available" and r["arm"] == "skill_new":
                r["response_text"] = "Reused: none fit (4 results checked)\nChange: custom stdlib\nRisk: low"

        md = render_tool_ab_docs.render_markdown_block(mutated)
        html_block = render_tool_ab_docs.render_html_block(mutated)

        # Must NOT claim "所有读法下新工具臂均高于旧工具臂" or "方向一致" when new_lo <= old_hi.
        self.assertNotIn("所有读法下新工具臂均高于旧工具臂", md)
        self.assertNotIn("方向一致、幅度对口径敏感", html_block)
        self.assertIn("当前数据各读法下新工具臂未高于旧工具臂", md)
        self.assertIn("当前数据各读法下新工具臂未高于旧工具臂", html_block)
        self.assertIn("alt-test-model", html_block)

        # Dynamic _offline_md_section must NOT hardcode mustakimali/csvtosqlite when absent from mutated data.
        off_md = render_tool_ab_docs._offline_md_section(mutated)
        self.assertNotIn("mustakimali/csvtosqlite", off_md)
        self.assertNotIn("明确选用提升，主要来自三点叠加", off_md)

        # Also test reversed offline summary metrics: no false "微增" / "更靠前" / "降到".
        off = copy.deepcopy(render_tool_ab_docs._load_offline())
        off["summary"]["old_rel_total"] = 25
        off["summary"]["new_rel_total"] = 18
        off["summary"]["old_mean_first_rel_rank"] = 2.0
        off["summary"]["new_mean_first_rel_rank"] = 4.5
        off["summary"]["old_junk_total"] = 1
        off["summary"]["new_junk_total"] = 4
        rev_md = render_tool_ab_docs._offline_md_section(mutated, off=off)
        self.assertNotIn("微增", rev_md)
        self.assertNotIn("位置更靠前", rev_md)
        self.assertIn("位置更靠后", rev_md)
        self.assertIn("从 1 升至 4", rev_md)


if __name__ == "__main__":
    unittest.main()
