from __future__ import annotations

import unittest

from scripts import ab_compare


def _arm(*, rel=0.0, lines=10.0, trunc=0, runs=6, delivered=50.0, nonexist=1, prompt_tok=100, comp_tok=50, total_tok=150, lat=3.0):
    return {
        "relevant_repo_run_pct": rel, "usable_repo_run_pct": rel, "mean_code_lines": lines,
        "mean_prompt_tokens": prompt_tok, "mean_completion_tokens": comp_tok, "mean_total_tokens": total_tok,
        "mean_latency_s": lat, "truncated_runs": trunc, "runs": runs,
        "delivered_proxy_pct": delivered, "nonexistent_citations": nonexist,
    }


class TestAbCompare(unittest.TestCase):
    def _results(self, skill_arm, skill_texts=("a", "b")):
        runs = []
        for rep, txt in enumerate(skill_texts, 1):
            runs.append({"case_id": "c1", "repeat": rep, "arm": "baseline", "response_text": txt})
            runs.append({"case_id": "c1", "repeat": rep, "arm": "skill", "response_text": txt + "-s"})
        per_case = [{"case_id": "c1", "label": "案例一", "category": "oss_available", "baseline": _arm(), "skill": skill_arm}]
        return {
            "skill_version": "1.3.5",
            "config": {"model": "m", "temperature": 0.4, "num_predict": 768, "repeats": 2},
            "runs": runs,
            "summary": {"overall": {"baseline": _arm(), "skill": skill_arm}, "per_case": per_case},
        }

    def test_count_identical_arm(self):
        old = self._results(_arm(), ("same", "old-only"))
        new = self._results(_arm(), ("same", "changed"))
        self.assertEqual(ab_compare.count_identical_arm(old, new, "baseline"), (1, 2))

    def test_render_comparison_has_three_arms_and_deltas(self):
        old = self._results(_arm(rel=5.1, lines=11.38, trunc=4, delivered=38.5, nonexist=6))
        new = self._results(_arm(rel=0.0, lines=7.15, trunc=1, delivered=28.2, nonexist=2))
        new["skill_version"] = "1.3.7"
        md = ab_compare.render_comparison(old, new)
        self.assertIn("指标三方对比", md)
        self.assertIn("2/2 条原始回复逐字节完全一致", md)
        self.assertIn("引用不存在仓库次数 | 1 | 6 | 2 |", md)
        self.assertIn("11.38 / 7.15", md)


if __name__ == "__main__":
    unittest.main()
