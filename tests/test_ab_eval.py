"""Offline unit tests for scripts/ab_eval.py (never calls Ollama or GitHub API)."""

from __future__ import annotations

import unittest

from scripts import ab_eval as ab


class TestAbEvalMetrics(unittest.TestCase):
    def test_repo_extraction_ignores_paths_and_mime_types(self):
        text = (
            "推荐 https://github.com/Breakthrough/PySceneDetect 和 `ffmpeg/ffmpeg`（或 `mifi/lossless-cut`）。\n"
            "路径 src/main.py、application/json、path/to/file.txt、usr/bin/env 都不是仓库；"
            "还可以参考 https://github.com/WyattBlue/auto-editor/tree/master/src 目录。"
        )
        repos = ab.extract_repo_candidates(text)
        self.assertEqual(repos, ["Breakthrough/PySceneDetect", "ffmpeg/ffmpeg", "mifi/lossless-cut", "WyattBlue/auto-editor"])
        self.assertEqual(ab.extract_repo_candidates("and/or, input/output, read/write, client/server"), [])
        self.assertEqual(ab.extract_repo_candidates("分支 feat/video-cut 和 fix/exif-cleaner，路径 pdf_files/output.pdf 或 CRC-16/CCITT-FALSE"), [])
        self.assertEqual(ab.extract_repo_candidates("结论 Join/Extend，档位 long-lived/maintained"), [])

    def test_code_block_lines_counting(self):
        text = "说明\n```python\nimport os\n\n# comment\nx = 1\n```\n再来一个\n```bash\necho hi\n```\n"
        self.assertEqual(ab.count_code_block_lines(text), 4)
        md_and_py = "```markdown\n# 标题\n- 条目\n```\n```python\nx = 1\n```"
        self.assertEqual(ab.count_code_block_lines(md_and_py), 1)
        blocks, ok = ab.count_python_syntax_ok("```python\ndef f(:\n```\n```python\nx = 1\n```")
        self.assertEqual((blocks, ok), (2, 1))

    def test_summary_surfaces_worse_and_negative_cases(self):
        cases = [
            {"id": "c1", "label": "开源任务1", "category": "oss_available", "prompt": "p"},
            {"id": "neg1", "label": "私有任务1", "category": "private_or_custom", "prompt": "p"},
        ]
        runs = []
        # Case 1: skill finds real repo -> improved
        for arm in ("baseline", "skill"):
            for rep in (1, 2):
                runs.append({
                    "case_id": "c1", "category": "oss_available", "arm": arm, "repeat": rep,
                    "cited_repos": ["a/b"] if arm == "skill" else [],
                    "verified_usable_repos": ["a/b"] if arm == "skill" else [],
                    "nonexistent_repos": [],
                    "usable_repo_count": 1 if arm == "skill" else 0,
                    "has_verified_usable_repo": arm == "skill",
                    "code_block_lines": 10 if arm == "skill" else 80,
                    "prompt_tokens": 2000 if arm == "skill" else 100,
                    "completion_tokens": 100, "total_tokens": 2100 if arm == "skill" else 200,
                    "latency_s": 5.0, "done_reason": "stop", "truncated": False,
                    "delivered_proxy": True,
                })
        # Negative case: skill hallucinates a nonexistent repo -> must land in worse_or_no_gain
        for arm in ("baseline", "skill"):
            runs.append({
                "case_id": "neg1", "category": "private_or_custom", "arm": arm, "repeat": 1,
                "cited_repos": ["fake/internal-parser"] if arm == "skill" else [],
                "verified_usable_repos": [],
                "nonexistent_repos": ["fake/internal-parser"] if arm == "skill" else [],
                "usable_repo_count": 0, "has_verified_usable_repo": False,
                "code_block_lines": 30, "prompt_tokens": 2000 if arm == "skill" else 100,
                "completion_tokens": 100, "total_tokens": 2100 if arm == "skill" else 200,
                "latency_s": 6.0, "done_reason": "stop", "truncated": False, "delivered_proxy": True,
            })
        summary = ab.build_summary(cases, runs)
        self.assertEqual(summary["per_case"][0]["improved"], True)
        self.assertEqual(summary["per_case"][1]["improved"], False)
        self.assertEqual(len(summary["worse_or_no_gain"]), 1)
        self.assertEqual(summary["worse_or_no_gain"][0]["case_id"], "neg1")
        self.assertEqual(summary["overall"]["skill"]["nonexistent_citations"], 1)

    def test_marker_injection_and_check_docs(self):
        html_text = f"<html><body>{ab.AB_BEGIN}\nTODO_AB_RESULTS\n{ab.AB_END}</body></html>"
        md_text = f"# Doc\n{ab.AB_BEGIN}\nTODO_AB_RESULTS\n{ab.AB_END}\n"
        arm_b = {"usable_repo_run_pct": 0, "relevant_repo_run_pct": 0, "mean_code_lines": 10, "mean_prompt_tokens": 100, "mean_completion_tokens": 50, "mean_total_tokens": 150, "mean_latency_s": 3, "delivered_proxy_pct": 100, "runs": 3, "truncated_runs": 0}
        arm_s = {"usable_repo_run_pct": 50, "relevant_repo_run_pct": 40, "mean_code_lines": 5, "mean_prompt_tokens": 2500, "mean_completion_tokens": 40, "mean_total_tokens": 800, "mean_latency_s": 4, "delivered_proxy_pct": 100, "runs": 3, "truncated_runs": 1}
        filled_html = ab.replace_markers(html_text, ab.render_html_table({
            "config": {"model": "m", "repeats": 1},
            "cases": [1],
            "runs": [1, 2],
            "summary": {
                "overall": {"baseline": arm_b, "skill": arm_s},
                "per_case": [{"label": "某案例", "category": "oss_available", "baseline": arm_b, "skill": arm_s, "improved": False}],
                "worse_or_no_gain": [{"label": "某案例", "reasons": ["token 变多"]}],
            },
        }))
        self.assertIn("无改善或变差的案例", filled_html)
        self.assertIn("某案例", filled_html)
        self.assertIn("TODO_AB_RESULTS", md_text)  # untouched until injected

    def test_committed_docs_have_real_filled_ab_tables(self):
        import json
        res_path = ab.ROOT / "evals" / "ab_results.json"
        data = json.loads(res_path.read_text(encoding="utf-8"))
        self.assertEqual(data["mode"], "real_ollama_generation")
        self.assertTrue(len(data["runs"]) >= 52)
        self.assertEqual(ab.check_docs(data), [])
        for name in ("index.html", "README.md"):
            txt = (ab.ROOT / name).read_text(encoding="utf-8")
            self.assertIn(str(data["summary"]["overall"]["skill"]["relevant_repo_run_pct"]), txt)


if __name__ == "__main__":
    unittest.main()
