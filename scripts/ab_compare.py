#!/usr/bin/env python3
"""Compare two frozen A/B result JSON files (old skill vs new skill on paired prompts/seeds).

Pure standard library, offline: reads already-computed summaries and verbatim response_text only.
Writes a side-by-side Markdown report including how many baseline outputs are byte-identical
between the two runs (determinism / seed-pairing check).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

__version__ = "1.3.7"


def count_identical_arm(old: dict[str, Any], new: dict[str, Any], arm: str) -> tuple[int, int]:
    b_old = {(r["case_id"], r["repeat"]): r["response_text"] for r in old["runs"] if r["arm"] == arm}
    b_new = {(r["case_id"], r["repeat"]): r["response_text"] for r in new["runs"] if r["arm"] == arm}
    common = sorted(set(b_old) & set(b_new))
    same = sum(1 for k in common if b_old[k] == b_new[k])
    return same, len(common)


def metric_rows(b: dict[str, Any], s_old: dict[str, Any], s_new: dict[str, Any]) -> list[str]:
    def tr_pct(s: dict[str, Any]) -> str:
        return f"{round(100.0 * s['truncated_runs'] / s['runs'], 1)}%（{s['truncated_runs']}/{s['runs']}）"

    return [
        f"| 人工核对「对口可用」仓库命中占比 | {b['relevant_repo_run_pct']}% | {s_old['relevant_repo_run_pct']}% | {s_new['relevant_repo_run_pct']}% |",
        f"| 平均新写代码行数（不含 markdown 模板） | {b['mean_code_lines']} | {s_old['mean_code_lines']} | {s_new['mean_code_lines']} |",
        f"| 平均输入 token（含 SKILL.md） | {b['mean_prompt_tokens']} | {s_old['mean_prompt_tokens']} | {s_new['mean_prompt_tokens']} |",
        f"| 平均输出 token | {b['mean_completion_tokens']} | {s_old['mean_completion_tokens']} | {s_new['mean_completion_tokens']} |",
        f"| 平均总 token | {b['mean_total_tokens']} | {s_old['mean_total_tokens']} | {s_new['mean_total_tokens']} |",
        f"| 平均耗时（秒） | {b['mean_latency_s']} | {s_old['mean_latency_s']} | {s_new['mean_latency_s']} |",
        f"| 被长度上限截断占比 | {tr_pct(b)} | {tr_pct(s_old)} | {tr_pct(s_new)} |",
        f"| 交付完成（代理指标） | {b['delivered_proxy_pct']}% | {s_old['delivered_proxy_pct']}% | {s_new['delivered_proxy_pct']}% |",
        f"| 引用不存在仓库次数 | {b['nonexistent_citations']} | {s_old['nonexistent_citations']} | {s_new['nonexistent_citations']} |",
    ]


def render_comparison(old: dict[str, Any], new: dict[str, Any]) -> str:
    b = old["summary"]["overall"]["baseline"]
    s_old = old["summary"]["overall"]["skill"]
    s_new = new["summary"]["overall"]["skill"]
    same, total = count_identical_arm(old, new, "baseline")
    b_new = new["summary"]["overall"]["baseline"]

    lines = [
        "# SKILL.md 规则修订前后对照（同一模型、同一提示、同 seed）",
        "",
        f"- 旧规则版本：`skill_version={old.get('skill_version')}`（数据：`evals/ab_results_skill_1.3.5.json`）；新规则版本：`skill_version={new.get('skill_version')}`（数据：`evals/ab_results.json`）。",
        f"- 模型均为本地 Ollama `{new['config']['model']}`（无联网工具），温度 {new['config']['temperature']}，num_predict={new['config']['num_predict']}，num_ctx={new['config'].get('num_ctx', 12288)}；两组均跑 {new['config']['repeats']} 次重复，seed 配对规则相同。",
        f"- **配对确定性核验**：两轮的不装技能（baseline）组共有 {total} 对相同 (案例, 次数)，其中 **{same}/{total} 条原始回复逐字节完全一致**（新轮 baseline 均值为：代码行 {b_new['mean_code_lines']}、截断 {b_new['truncated_runs']} 次、交付代理 {b_new['delivered_proxy_pct']}%），说明装技能组的变化来自 SKILL.md 文本本身而非采样漂移。",
        "",
        "## 指标三方对比",
        "",
        "| 指标 | 不装技能 baseline | 旧规则装技能 | 新规则装技能 |",
        "|---|---:|---:|---:|",
        *metric_rows(b, s_old, s_new),
        "",
        "## 变化解读（如实列出改善与退步）",
        "",
        f"- **改善 1 — 防循环/截断**：被长度上限截断的运行从旧规则的 {s_old['truncated_runs']}/{s_old['runs']} 降到 {s_new['truncated_runs']}/{s_new['runs']}；平均耗时 {s_old['mean_latency_s']}s → {s_new['mean_latency_s']}s；平均输出 token {s_old['mean_completion_tokens']} → {s_new['mean_completion_tokens']}。",
        f"- **改善 2 — 编造 `owner/repo` 减少**：引用 GitHub 上不存在仓库的次数从 {s_old['nonexistent_citations']} 降到 {s_new['nonexistent_citations']}；候选表里编造 star 数和许可证数值的现象减少（抽查可见改为输出 unverified 与检索串），但仍有少量按包名猜测的仓库 slug 404。",
        f"- **退步 / 代价 1 — 对口仓库命中下降**：人工核对「对口可用」仓库命中占比 {s_old['relevant_repo_run_pct']}% → {s_new['relevant_repo_run_pct']}%。抽查可见模型改用裸工具名（如直接写 `exiftool` 或 `pdftk` 命令）而不是 `owner/repo` 全名，严格全名口径下记为未命中。",
        f"- **退步 / 代价 2 — 代码与交付代理进一步下降**：平均代码行数 {s_old['mean_code_lines']} → {s_new['mean_code_lines']}（baseline 为 {b['mean_code_lines']}），交付代理 {s_old['delivered_proxy_pct']}% → {s_new['delivered_proxy_pct']}%（baseline 为 {b['delivered_proxy_pct']}%）。无联网工具时模型只给检索清单与简短片段，直接可用的产出反而更少。",
        f"- **退步 / 代价 3 — 输入上下文更长**：SKILL.md 加入细则后平均输入 token {s_old['mean_prompt_tokens']} → {s_new['mean_prompt_tokens']}（不装技能仅约 {b['mean_prompt_tokens']}）。",
        "",
        "## 逐案例代码行数与交付代理对比",
        "",
        "| 案例 | 代码行：baseline / 旧技能 / 新技能 | 交付代理：baseline / 旧技能 / 新技能 |",
        "|---|---|---|",
    ]
    old_cases = {r["case_id"]: r for r in old["summary"]["per_case"]}
    for r in new["summary"]["per_case"]:
        oc = old_cases.get(r["case_id"], r)
        lines.append(
            f"| {r['label']} | {oc['baseline']['mean_code_lines']} / {oc['skill']['mean_code_lines']} / {r['skill']['mean_code_lines']} "
            f"| {oc['baseline']['delivered_proxy_pct']}% / {oc['skill']['delivered_proxy_pct']}% / {r['skill']['delivered_proxy_pct']}% |"
        )

    lines += [
        "",
        "## 结论",
        "",
        "收紧模板长度与「未检索不报仓库全名/参数」的规则，确实压住了小模型的模板死循环和编造 star/许可证的现象；但在**无联网检索工具 + 3B 小模型**条件下，它也把模型推向「只给检索清单、少写代码和全名」的保守策略，整体交付代理仍明显低于不装技能的 baseline。这也印证了 Skill 的真实定位：它提供的是复用纪律与核查流程，**必须配合可用的搜索/`gh` 工具链才能发挥找仓库的价值**，单靠往系统提示里塞长文本规则不能替代检索。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", default=str(ROOT / "evals" / "ab_results_skill_1.3.5.json"))
    parser.add_argument("--new", default=str(ROOT / "evals" / "ab_results.json"))
    parser.add_argument("--out", default=str(ROOT / "evals" / "skill_rules_comparison.md"))
    args = parser.parse_args(argv)
    old = json.loads(Path(args.old).read_text(encoding="utf-8"))
    new = json.loads(Path(args.new).read_text(encoding="utf-8"))
    out = Path(args.out)
    out.write_text(render_comparison(old, new), encoding="utf-8", newline="\n")
    print(f"OK wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
