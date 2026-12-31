"""Offline unit tests for scripts/ab_eval.py (never calls Ollama or GitHub API)."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import unittest
import urllib.error
from unittest import mock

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
        self.assertEqual(ab.extract_repo_candidates("Ubuntu/Debian, CentOS/RHEL, EXIF/GPS, frames/frame_"), [])
        self.assertEqual(ab.extract_repo_candidates("macOS/Linux, Windows/Linux, shots/frame_"), [])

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
        for name in ("index.html", "docs/EXPERIMENTS.md"):
            txt = (ab.ROOT / name).read_text(encoding="utf-8")
            start, end = (ab.AB_BEGIN, ab.AB_END)
            block = txt.split(start, 1)[1].split(end, 1)[0]
            self.assertIn("引用不存在的 GitHub 仓库次数", block)

    def test_committed_docs_have_real_filled_ab_tools_tables(self):
        res_path = ab.ROOT / "evals" / "ab_tools_results.json"
        self.assertTrue(res_path.is_file(), f"missing {res_path}")
        data = json.loads(res_path.read_text(encoding="utf-8"))
        self.assertEqual(data["mode"], "real_ollama_generation")
        self.assertIs(data["tools_enabled"], True)
        self.assertEqual(len(data["runs"]), 78)
        self.assertGreaterEqual(len(data["runs"]), 52)
        for run in data["runs"]:
            self.assertEqual(run["unreviewed_usable_repos"], [])
        self.assertEqual(ab.check_docs(data), [])
        skill = data["summary"]["overall"]["skill"]
        rel_pct = f"{skill['relevant_repo_run_pct']}%"
        tool_pct = f"{skill['tool_used_pct']}%"
        for name in ("index.html", "docs/EXPERIMENTS.md"):
            txt = (ab.ROOT / name).read_text(encoding="utf-8")
            start = txt.find(ab.AB_TOOLS_BEGIN)
            end = txt.find(ab.AB_TOOLS_END)
            self.assertNotEqual(start, -1, f"{name}: missing {ab.AB_TOOLS_BEGIN}")
            self.assertGreater(end, start, f"{name}: missing {ab.AB_TOOLS_END}")
            block = txt[start:end + len(ab.AB_TOOLS_END)]
            self.assertIn(rel_pct, block)
            self.assertIn(tool_pct, block)

    def test_run_rbb_candidates_tool_expands_chinese_and_caches(self):
        empty_api_proc = subprocess.CompletedProcess(
            args=["gh", "api", "search/repositories?..."],
            returncode=0,
            stdout=json.dumps({"items": []}),
            stderr="",
        )
        backoff_items = {
            "items": [
                {
                    "full_name": "legacy/archived-splitter",
                    "stargazers_count": 900,
                    "license": {"spdx_id": "MIT"},
                    "pushed_at": "2020-01-01T00:00:00Z",
                    "description": "Old archived scene splitter",
                    "html_url": "https://github.com/legacy/archived-splitter",
                    "archived": True,
                },
                {
                    "full_name": "unlicensed/huge-mirror",
                    "stargazers_count": 9999,
                    "license": {"spdx_id": "NOASSERTION"},
                    "pushed_at": "2026-10-01T00:00:00Z",
                    "description": "No real SPDX license",
                    "html_url": "https://github.com/unlicensed/huge-mirror",
                    "archived": False,
                },
                {
                    "full_name": "tiny/student-demo",
                    "stargazers_count": 5,
                    "license": {"spdx_id": "MIT"},
                    "pushed_at": "2026-09-01T00:00:00Z",
                    "description": "Tiny low-star demo",
                    "html_url": "https://github.com/tiny/student-demo",
                    "archived": False,
                },
                {
                    "full_name": "Breakthrough/PySceneDetect",
                    "stargazers_count": 4200,
                    "license": {"spdx_id": "BSD-3-Clause"},
                    "pushed_at": "2026-11-15T12:30:00Z",
                    "description": "Video scene cut and transition detection CLI",
                    "html_url": "https://github.com/Breakthrough/PySceneDetect",
                    "archived": False,
                },
            ]
        }
        backoff_proc = subprocess.CompletedProcess(
            args=["gh", "api", "search/repositories?..."],
            returncode=0,
            stdout=json.dumps(backoff_items),
            stderr="",
        )
        cache: dict[str, dict] = {}
        with mock.patch(
            "scripts.ab_eval.subprocess.run",
            side_effect=[empty_api_proc, backoff_proc],
        ) as mock_run:
            empty_res = ab.run_rbb_candidates_tool("   ", search_cache=cache)
            self.assertEqual(empty_res["error"], "empty query")
            self.assertEqual(empty_res["candidates"], [])
            mock_run.assert_not_called()

            # 3-term query ("video ffmpeg clip") returns empty -> backs off to 2-term ("video ffmpeg")
            first = ab.run_rbb_candidates_tool("视频按场景切片", search_cache=cache)
            second = ab.run_rbb_candidates_tool("视频按场景切片", search_cache=cache)

        self.assertEqual(mock_run.call_count, 2)
        cmd1 = mock_run.call_args_list[0][0][0]
        cmd2 = mock_run.call_args_list[1][0][0]
        self.assertEqual(cmd1[1], "api")
        self.assertTrue(cmd1[2].startswith("search/repositories?"))
        self.assertIn("video+ffmpeg+clip", cmd1[2])
        self.assertIn("in%3Aname%2Cdescription%2Ctopics+archived%3Afalse", cmd1[2])
        self.assertIn("sort=stars", cmd1[2])
        self.assertIn("per_page=25", cmd1[2])

        self.assertEqual(cmd2[1], "api")
        self.assertTrue(cmd2[2].startswith("search/repositories?"))
        self.assertIn("q=video+ffmpeg+in%3Aname", cmd2[2])

        expanded = first["expanded_query"]
        self.assertTrue(expanded and expanded.isascii())
        self.assertEqual(expanded, "video ffmpeg clip")

        # Archived skipped; valid-license + stars>=20 sorted first, then low-star licensed, then unlicensed
        self.assertEqual(
            [c["repo"] for c in first["candidates"]],
            ["Breakthrough/PySceneDetect", "tiny/student-demo", "unlicensed/huge-mirror"],
        )
        cand = first["candidates"][0]
        self.assertEqual(cand["repo"], "Breakthrough/PySceneDetect")
        self.assertEqual(cand["stars"], 4200)
        self.assertEqual(cand["license"], "BSD-3-Clause")
        self.assertEqual(cand["pushed_at"], "2026-11-15")
        self.assertEqual(cand["url"], "https://github.com/Breakthrough/PySceneDetect")
        self.assertIn("scene", cand["description"].lower())
        self.assertEqual(second, first)

        # When 3-term query already yields >=3 strong licensed repos, no 2-term backoff runs;
        # connector/generic stopwords ("the", "for", "cli", "tool", "files") are filtered out.
        strong_items = {
            "items": [
                {
                    "full_name": f"org/repo{i}",
                    "stargazers_count": 100 * i,
                    "license": {"spdx_id": "MIT"},
                    "pushed_at": "2026-11-01T00:00:00Z",
                    "description": f"Strong repo {i}",
                    "html_url": f"https://github.com/org/repo{i}",
                    "archived": False,
                }
                for i in (1, 2, 3)
            ]
        }
        strong_proc = subprocess.CompletedProcess(
            args=["gh", "api", "search/repositories?..."],
            returncode=0,
            stdout=json.dumps(strong_items),
            stderr="",
        )
        with mock.patch("scripts.ab_eval.subprocess.run", return_value=strong_proc) as mock_strong:
            res_strong = ab.run_rbb_candidates_tool(
                "http load benchmark cli tool for files",
                search_cache=cache,
            )
        mock_strong.assert_called_once()
        self.assertEqual(res_strong["expanded_query"], "http load benchmark")
        self.assertEqual([c["repo"] for c in res_strong["candidates"]], ["org/repo3", "org/repo2", "org/repo1"])

    def test_call_ollama_with_tools_executes_tool_turn_and_accumulates_tokens(self):
        turn1_resp = {
            "prompt_eval_count": 320,
            "eval_count": 45,
            "done_reason": "stop",
            "message": {
                "role": "assistant",
                "content": "",
                "thinking": "search github first",
                "tool_calls": [
                    {
                        "function": {
                            "name": "rbb_candidates",
                            "arguments": {"need": "video scene split"},
                        }
                    }
                ],
            },
        }
        turn2_resp = {
            "prompt_eval_count": 480,
            "eval_count": 115,
            "done_reason": "stop",
            "message": {
                "role": "assistant",
                "content": "Use https://github.com/Breakthrough/PySceneDetect to split video by scene.",
                "thinking": "summarize result",
            },
        }

        def make_http_resp(payload: dict) -> mock.MagicMock:
            cm = mock.MagicMock()
            cm.__enter__.return_value.read.return_value = json.dumps(payload).encode("utf-8")
            return cm

        runner_calls: list[tuple[str, dict | None]] = []

        def dummy_tool_runner(need: str, *, search_cache=None) -> dict:
            runner_calls.append((need, search_cache))
            return {
                "query": need,
                "expanded_query": "video scene split",
                "candidates": [
                    {
                        "repo": "Breakthrough/PySceneDetect",
                        "stars": 4200,
                        "license": "BSD-3-Clause",
                        "pushed_at": "2026-11-15",
                        "description": "Scene detection tool",
                        "url": "https://github.com/Breakthrough/PySceneDetect",
                    }
                ],
            }

        cache: dict[str, dict] = {}
        with mock.patch(
            "scripts.ab_eval.urllib.request.urlopen",
            side_effect=[make_http_resp(turn1_resp), make_http_resp(turn2_resp)],
        ) as mock_urlopen:
            res = ab.call_ollama_with_tools(
                "http://127.0.0.1:11434",
                "qwen3:test",
                "system prompt",
                "视频按场景切片",
                temperature=0.0,
                num_predict=512,
                seed=42,
                search_cache=cache,
                tool_runner=dummy_tool_runner,
            )

        self.assertEqual(mock_urlopen.call_count, 2)
        self.assertEqual(runner_calls, [("video scene split", cache)])
        self.assertEqual(res["prompt_tokens"], 800)
        self.assertEqual(res["completion_tokens"], 160)
        self.assertEqual(res["done_reason"], "stop")
        self.assertEqual(
            res["content"],
            "Use https://github.com/Breakthrough/PySceneDetect to split video by scene.",
        )
        self.assertEqual(
            res["tool_calls"],
            [
                {
                    "name": "rbb_candidates",
                    "need": "video scene split",
                    "expanded_query": "video scene split",
                    "returned_repos": ["Breakthrough/PySceneDetect"],
                }
            ],
        )
        second_req = mock_urlopen.call_args_list[1][0][0]
        second_payload = json.loads(second_req.data.decode("utf-8"))
        tool_msgs = [m for m in second_payload["messages"] if m.get("role") == "tool"]
        self.assertEqual(len(tool_msgs), 1)
        self.assertIn("Breakthrough/PySceneDetect", tool_msgs[0]["content"])

    def test_analyze_run_and_summarize_group_track_tool_usage(self):
        case = {"id": "exif-cleaner", "category": "oss_available"}
        repo_lookup = {
            "exiftool/exiftool": {
                "repo": "exiftool/exiftool",
                "exists": True,
                "usable": True,
                "license": "Artistic-2.0",
                "archived": False,
                "pushed_at": "2026-11-01T00:00:00Z",
            }
        }
        tool_events = [
            {
                "name": "rbb_candidates",
                "need": "strip exif gps",
                "expanded_query": "exif strip gps",
                "returned_repos": ["exiftool/exiftool"],
            }
        ]
        raw_used = {
            "content": "Use https://github.com/exiftool/exiftool (`exiftool -all= *.jpg`).",
            "prompt_tokens": 500,
            "completion_tokens": 100,
            "latency_s": 2.5,
            "done_reason": "stop",
            "tool_calls": tool_events,
        }
        raw_unused = {
            "content": "```python\n" + "\n".join(f"x{i} = {i}" for i in range(10)) + "\n```",
            "prompt_tokens": 400,
            "completion_tokens": 120,
            "latency_s": 2.0,
            "done_reason": "stop",
            "tool_calls": [],
        }
        raw_no_tool_field = {
            "content": "```python\n" + "\n".join(f"y{i} = {i}" for i in range(10)) + "\n```",
            "prompt_tokens": 300,
            "completion_tokens": 80,
            "latency_s": 1.5,
            "done_reason": "stop",
        }

        with mock.patch("scripts.ab_eval.gh_verify_repo") as mock_verify:
            rec_used = ab.analyze_run(case, "skill", 1, 100, raw_used, repo_lookup)
            rec_unused = ab.analyze_run(case, "skill", 2, 101, raw_unused, repo_lookup)
            rec_legacy = ab.analyze_run(case, "baseline", 1, 100, raw_no_tool_field, repo_lookup)
            mock_verify.assert_not_called()

        self.assertEqual(rec_used["tool_calls"], tool_events)
        self.assertEqual(rec_used["tool_call_count"], 1)
        self.assertIs(rec_used["tool_used"], True)

        self.assertEqual(rec_unused["tool_calls"], [])
        self.assertEqual(rec_unused["tool_call_count"], 0)
        self.assertIs(rec_unused["tool_used"], False)

        self.assertNotIn("tool_calls", rec_legacy)
        self.assertNotIn("tool_call_count", rec_legacy)
        self.assertNotIn("tool_used", rec_legacy)

        summary_three = ab.summarize_group([rec_used, rec_unused, rec_legacy])
        self.assertEqual(summary_three["tool_used_runs"], 1)
        self.assertEqual(summary_three["tool_used_pct"], 33.3)

        summary_two = ab.summarize_group([rec_used, rec_unused])
        self.assertEqual(summary_two["tool_used_runs"], 1)
        self.assertEqual(summary_two["tool_used_pct"], 50.0)


    def test_private_off_topic_repo_counts_as_force_fit(self):
        case = {"id": "private-rbbx-binary", "label": "私有二进制解析", "category": "private_or_custom", "prompt": "p"}
        repo_lookup = {
            "lzhpo/logging-tracer": {"repo": "lzhpo/logging-tracer", "exists": True, "usable": True, "url": "https://github.com/lzhpo/logging-tracer"},
            "kubetail-org/kubetail": {"repo": "kubetail-org/kubetail", "exists": True, "usable": True, "url": "https://github.com/kubetail-org/kubetail"},
        }
        runs = []
        runs.append(ab.analyze_run(case, "baseline", 1, 10, {"content": "```python\n" + "\n".join(f"x{i}={i}" for i in range(12)) + "\n```", "done_reason": "stop"}, repo_lookup))
        runs.append(ab.analyze_run(case, "skill", 1, 10, {"content": "推荐 [kubetail-org/kubetail](https://github.com/kubetail-org/kubetail) 来解析这种私有格式\n```python\n" + "\n".join(f"y{i}={i}" for i in range(14)) + "\n```", "done_reason": "stop"}, repo_lookup))
        s = ab.build_summary([case], runs)
        pc = s["per_case"][0]
        self.assertFalse(pc["improved"])
        self.assertEqual(pc["skill"]["off_topic_citations"], 1)
        self.assertIn("硬凑了不对口仓库", pc["note"])
        self.assertNotIn("无私有需求强凑", pc["note"])
        html_out = ab.render_html_table({
            "mode": "real_ollama_generation", "tools_enabled": True,
            "config": {"model": "m", "repeats": 1, "skill_injection_tokens": 5900},
            "cases": [case], "runs": runs, "summary": s,
        })
        self.assertIn("引用不存在的 GitHub 仓库次数", html_out)
        self.assertIn("引用不对口仓库次数", html_out)
        self.assertNotIn("正常交付定制代码", html_out)

    def test_reports_generate_dynamic_notes_and_single_skill_token_cost(self):
        cases_one = [{"id": "json-diff-cli", "label": "JSON 对比", "category": "oss_available", "prompt": "p"}]
        rl = {
            "ebroecker/canmatrix": {"repo": "ebroecker/canmatrix", "exists": True, "usable": True, "url": "https://github.com/ebroecker/canmatrix"},
        }
        runs = [
            ab.analyze_run(cases_one[0], "skill", 1, 1, {"content": "[ebroecker/canmatrix](https://github.com/ebroecker/canmatrix) 可用\n```bash\ncmd a\ncmd b\n```", "done_reason": "stop", "prompt_tokens": 20000, "completion_tokens": 100, "latency_s": 5}, rl),
            ab.analyze_run(cases_one[0], "baseline", 1, 1, {"content": "b", "done_reason": "stop", "prompt_tokens": 50, "completion_tokens": 50, "latency_s": 2}, rl),
        ]
        cases = cases_one
        res = {
            "mode": "real_ollama_generation", "tools_enabled": True,
            "generated_at": "2026-12-30T00:00:00Z", "skill_version": "1.3.9",
            "config": {"model": "m", "repeats": 1, "temperature": 0.4, "num_predict": 768, "skill_injection_tokens": 5980, "oss_count": 1, "custom_count": 0},
            "cases": cases, "runs": runs,
        }
        res["summary"] = ab.build_summary(cases, runs)
        html_out = ab.render_html_table(res)
        md_out = ab.render_markdown_report(res)
        self.assertNotIn("给压测推荐 pytest", html_out)
        self.assertIn("ebroecker/canmatrix", html_out)
        self.assertNotIn("不能外推到带联网检索工具", md_out)
        self.assertNotIn("无联网工具时", md_out)
        self.assertIn("5,980", md_out)
        self.assertIn("SKILL.md 单次注入实测约 5,980 token", md_out)

    def test_three_arm_hint_summary_and_holdout_zero_overlap(self):
        import json
        from server.research import ZH_EN_HINTS
        holdout = json.loads((ab.ROOT / "evals" / "ab_holdout_cases.json").read_text(encoding="utf-8"))["cases"]
        self.assertEqual(len(holdout), 12)
        orig_ids = {c["id"] for c in json.loads((ab.ROOT / "evals" / "ab_cases.json").read_text(encoding="utf-8"))["cases"]}
        self.assertFalse(orig_ids & {c["id"] for c in holdout})
        for c in holdout:
            for key in ZH_EN_HINTS:
                self.assertNotIn(key, c["prompt"], f"{c['id']} leaked hint keyword {key}")

        cases = [{"id": "h1", "label": "新题1", "category": "oss_available", "prompt": "p"}]
        runs = []
        for arm in ("baseline", "hint", "skill"):
            runs.append(ab.analyze_run(cases[0], arm, 1, 5, {"content": "```python\nprint(1)\n```\n" * 1 + "print" * 20 if False else "```python\n" + "\n".join(f"v{i}=1" for i in range(10)) + "\n```", "done_reason": "stop"}, {}))
        s = ab.build_summary(cases, runs, arms=["baseline", "hint", "skill"])
        self.assertEqual(list(s["overall"].keys()), ["baseline", "hint", "skill"])
        res = {"config": {"model": "m", "repeats": 1, "num_predict": 768, "oss_count": 1, "custom_count": 0}, "cases": cases, "runs": runs, "summary": s, "tools_enabled": True, "holdout": True, "mode": "real_ollama_generation"}
        html_out = ab.render_html_table(res)
        md_block = ab.markdown_block_for(res)
        self.assertIn("只加一句提示", html_out)
        self.assertIn("只加一句提示 hint", md_block)
        self.assertIn("RBB:AB_HOLDOUT:BEGIN", html_out)

    def test_committed_holdout_results_real_reviewed_and_docs_synced(self):
        import json
        holdout_path = ab.ROOT / "evals" / "ab_holdout_results.json"
        data = json.loads(holdout_path.read_text(encoding="utf-8"))
        self.assertEqual(data.get("mode"), "real_ollama_generation")
        self.assertTrue(data.get("holdout"))
        self.assertTrue(data.get("tools_enabled"))
        self.assertEqual(data["config"].get("arms"), ["baseline", "hint", "skill"])
        self.assertEqual(len(data["runs"]), 108)
        self.assertGreater(int(data["config"].get("skill_injection_tokens", 0)), 0)
        for r in data["runs"]:
            self.assertEqual(r.get("unreviewed_usable_repos", []), [], f"unreviewed repos left in {r['case_id']}")
        for fname in ("ab_results.json", "ab_tools_results.json", "ab_holdout_results.json"):
            payload = json.loads((ab.ROOT / "evals" / fname).read_text(encoding="utf-8"))
            self.assertEqual(ab.check_docs(payload), [], f"check_docs failed for {fname}")

    def test_gh_verify_repo_falls_back_to_urllib_when_gh_unavailable(self):
        recent_push = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        repo_payload = {
            "full_name": "acme/verified-tool",
            "license": {"spdx_id": "MIT"},
            "archived": False,
            "pushed_at": recent_push,
            "stargazers_count": 321,
            "description": "Verified via urllib fallback",
        }

        def make_http_resp(payload: dict) -> mock.MagicMock:
            cm = mock.MagicMock()
            cm.__enter__.return_value.read.return_value = json.dumps(payload).encode("utf-8")
            return cm

        for exc in (
            FileNotFoundError("gh not found"),
            OSError("exec format error"),
            subprocess.TimeoutExpired(cmd=["gh", "api", "repos/acme/verified-tool"], timeout=30),
        ):
            with self.subTest(exc=type(exc).__name__):
                with (
                    mock.patch("scripts.ab_eval.subprocess.run", side_effect=exc) as mock_run,
                    mock.patch(
                        "scripts.ab_eval.urllib.request.urlopen",
                        return_value=make_http_resp(repo_payload),
                    ) as mock_urlopen,
                ):
                    result = ab.gh_verify_repo("acme/verified-tool")

                mock_run.assert_called_once()
                mock_urlopen.assert_called_once()
                req = mock_urlopen.call_args[0][0]
                self.assertEqual(req.full_url, "https://api.github.com/repos/acme/verified-tool")
                self.assertIs(result["exists"], True)
                self.assertIs(result["usable"], True)
                self.assertEqual(result["license"], "MIT")
                self.assertEqual(result["stars"], 321)
                self.assertEqual(result["url"], "https://github.com/acme/verified-tool")

        # 404 via urllib fallback when gh is missing returns exists=False without crashing.
        err_404 = urllib.error.HTTPError(
            "https://api.github.com/repos/acme/missing", 404, "Not Found", {}, None
        )
        with (
            mock.patch("scripts.ab_eval.subprocess.run", side_effect=FileNotFoundError("gh not found")),
            mock.patch("scripts.ab_eval.urllib.request.urlopen", side_effect=err_404),
        ):
            res_404 = ab.gh_verify_repo("acme/missing")
        self.assertIs(res_404["exists"], False)
        self.assertIs(res_404["usable"], False)

        # Network error in urllib fallback returns unverified without crashing.
        with (
            mock.patch("scripts.ab_eval.subprocess.run", side_effect=FileNotFoundError("gh not found")),
            mock.patch("scripts.ab_eval.urllib.request.urlopen", side_effect=OSError("offline")),
        ):
            res_offline = ab.gh_verify_repo("acme/offline-repo")
        self.assertEqual(res_offline["exists"], "unverified")
        self.assertIs(res_offline["usable"], False)
        self.assertIn("offline", res_offline["error"])

    def test_gh_api_search_graceful_fallback_when_gh_unavailable(self):
        for exc, expected_substr in (
            (FileNotFoundError("gh not found"), "gh CLI not available: gh not found"),
            (OSError("permission denied"), "gh CLI not available: permission denied"),
            (
                subprocess.TimeoutExpired(cmd=["gh", "api", "search/repositories?..."], timeout=30),
                "gh api search timed out",
            ),
        ):
            with self.subTest(exc=type(exc).__name__):
                with (
                    mock.patch("scripts.ab_eval.subprocess.run", side_effect=exc) as mock_run,
                    mock.patch("scripts.ab_eval.urllib.request.urlopen") as mock_urlopen,
                ):
                    cands, err = ab._gh_api_search("http load benchmark", per_page=10)

                mock_run.assert_called_once()
                mock_urlopen.assert_not_called()
                self.assertEqual(cands, [])
                self.assertEqual(err, expected_substr)

        # End-to-end tool call degrades to an error dict instead of raising FileNotFoundError.
        with mock.patch("scripts.ab_eval.subprocess.run", side_effect=FileNotFoundError("gh not found")):
            tool_out = ab.run_rbb_candidates_tool("http load benchmark")
        self.assertEqual(tool_out["candidates"], [])
        self.assertIn("gh CLI not available", tool_out["error"])


if __name__ == "__main__":
    unittest.main()
