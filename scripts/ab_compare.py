#!/usr/bin/env python3
"""Compare two frozen A/B result JSON files (old skill vs new skill on paired prompts/seeds).

Pure standard library, offline: reads already-computed summaries and verbatim response_text only.
Writes a side-by-side Markdown report including how many baseline outputs are byte-identical
between the two runs (determinism / seed-pairing check). All narrative is computed from the
actual metrics (never hardcoded to a previous experiment's outcome).
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

__version__ = "1.3.18"

AB_COMPARE_BEGIN = "<!-- RBB:AB_COMPARE:BEGIN -->"
AB_COMPARE_END = "<!-- RBB:AB_COMPARE:END -->"

ADAPT_SET_NOTE = (
    "样本属性：复用实验 C 的 12 题（已用于诊断 v1.3.9 并据此修订 v1.3.10），现已转为规则诊断/调优集，"
    "不能当作纯样本外泛化证据；真正样本外检验请见下方第二轮全新留出集实验。"
)


def count_identical_arm(old: dict[str, Any], new: dict[str, Any], arm: str) -> tuple[int, int]:
    b_old = {(r["case_id"], r["repeat"]): r["response_text"] for r in old["runs"] if r["arm"] == arm}
    b_new = {(r["case_id"], r["repeat"]): r["response_text"] for r in new["runs"] if r["arm"] == arm}
    common = sorted(set(b_old) & set(b_new))
    same = sum(1 for k in common if b_old[k] == b_new[k])
    return same, len(common)


def metric_rows(b: dict[str, Any], s_old: dict[str, Any], s_new: dict[str, Any]) -> list[str]:
    def tr_pct(s: dict[str, Any]) -> str:
        return f"{round(100.0 * s['truncated_runs'] / s['runs'], 1)}%（{s['truncated_runs']}/{s['runs']}）"

    rows = [
        f"| 人工核对「对口可用」仓库命中占比 | {b['relevant_repo_run_pct']}% | {s_old['relevant_repo_run_pct']}% | {s_new['relevant_repo_run_pct']}% |",
        f"| 主动调用简化检索工具的运行占比 | {b.get('tool_used_pct', 0)}% | {s_old.get('tool_used_pct', 0)}% | {s_new.get('tool_used_pct', 0)}% |",
        f"| 平均新写代码行数（不含 markdown 模板） | {b['mean_code_lines']} | {s_old['mean_code_lines']} | {s_new['mean_code_lines']} |",
        f"| 平均输入 token（含 SKILL.md） | {b['mean_prompt_tokens']} | {s_old['mean_prompt_tokens']} | {s_new['mean_prompt_tokens']} |",
        f"| 平均输出 token | {b['mean_completion_tokens']} | {s_old['mean_completion_tokens']} | {s_new['mean_completion_tokens']} |",
        f"| 平均总 token | {b['mean_total_tokens']} | {s_old['mean_total_tokens']} | {s_new['mean_total_tokens']} |",
        f"| 平均耗时（秒） | {b['mean_latency_s']} | {s_old['mean_latency_s']} | {s_new['mean_latency_s']} |",
        f"| 被长度上限截断占比 | {tr_pct(b)} | {tr_pct(s_old)} | {tr_pct(s_new)} |",
        f"| 交付完成（代理指标，未沙箱验收） | {b['delivered_proxy_pct']}% | {s_old['delivered_proxy_pct']}% | {s_new['delivered_proxy_pct']}% |",
        f"| 引用不对口仓库次数 | {b.get('off_topic_citations', 0)} | {s_old.get('off_topic_citations', 0)} | {s_new.get('off_topic_citations', 0)} |",
        f"| 引用不存在仓库次数 | {b['nonexistent_citations']} | {s_old['nonexistent_citations']} | {s_new['nonexistent_citations']} |",
    ]
    return rows


def _delta_word(new_v: float, old_v: float, unit: str = "", higher_better: bool = True) -> str:
    if new_v > old_v:
        direction, good = "上升", higher_better
    elif new_v < old_v:
        direction, good = "下降", not higher_better
    else:
        return f"持平（{old_v}{unit}）"
    tag = "改善" if good else "变差"
    return f"{direction}（{old_v}{unit} → {new_v}{unit}，{tag}）"


def interpretation_lines(
    b: dict[str, Any],
    s_old: dict[str, Any],
    s_new: dict[str, Any],
    *,
    same: int,
    total: int,
    tools_enabled: bool,
) -> list[str]:
    if total and same == total:
        drift_note = (
            f"两轮 baseline 组 {same}/{total} 条原始回复逐字节完全一致，"
            "说明两轮采样基线稳定，装技能组变化主要来自 SKILL.md 文本修订（工具实时结果若随时间变化另见下述边界）。"
        )
    else:
        drift_note = (
            f"两轮 baseline 组仅 {same}/{total} 条原始回复逐字节一致"
            f"（温度非 0 且工具多轮对话下模型输出本身存在波动）。因此本表是观察性前后对比，"
            "不能把差值 100% 归因于 SKILL.md 文字改动。"
        )
    env_label = "挂载同名简化检索工具" if tools_enabled else "无联网纯文本"
    lines = [
        f"- **配对基线核验**：{drift_note}",
        f"- **对口仓库命中**：{_delta_word(s_new['relevant_repo_run_pct'], s_old['relevant_repo_run_pct'], '%', higher_better=True)}"
        f"（baseline 为 {b['relevant_repo_run_pct']}%）。",
        f"- **工具主动调用率**：{_delta_word(s_new.get('tool_used_pct', 0), s_old.get('tool_used_pct', 0), '%', higher_better=True)}"
        f"（baseline 为 {b.get('tool_used_pct', 0)}%）。",
        f"- **不对口仓库引用次数**：{_delta_word(s_new.get('off_topic_citations', 0), s_old.get('off_topic_citations', 0), '', higher_better=False)}"
        f"（baseline 为 {b.get('off_topic_citations', 0)} 次）。",
        f"- **平均新写代码行数**：{s_old['mean_code_lines']} → {s_new['mean_code_lines']}"
        f"（baseline 为 {b['mean_code_lines']} 行；代码行数高低不直接等同于质量，需结合沙箱验收）。",
        f"- **交付代理指标**：{_delta_word(s_new['delivered_proxy_pct'], s_old['delivered_proxy_pct'], '%', higher_better=True)}"
        f"（baseline 为 {b['delivered_proxy_pct']}%；该指标未做沙箱运行验收）。",
        f"- **平均输入 token（多轮累加）**：{_delta_word(round(s_new['mean_prompt_tokens'], 2), round(s_old['mean_prompt_tokens'], 2), '', higher_better=False)}"
        f"（baseline 为 {b['mean_prompt_tokens']}）。",
        f"- **结论边界**：在「本地 {env_label} + 单个 3B 量化小模型 + 作者人工非盲核对」条件下，"
        "单轮规则微调可能只改善特定题型，也可能推高保守度导致少写代码；须结合全新未调优留出集结果一起判断泛化效果。",
    ]
    return lines


def render_comparison(
    old: dict[str, Any],
    new: dict[str, Any],
    *,
    old_source: str = "evals/ab_results_skill_1.3.5.json",
    new_source: str = "evals/ab_results.json",
    set_note: str = "",
) -> str:
    b = old["summary"]["overall"]["baseline"]
    s_old = old["summary"]["overall"]["skill"]
    s_new = new["summary"]["overall"]["skill"]
    same, total = count_identical_arm(old, new, "baseline")
    b_new = new["summary"]["overall"]["baseline"]
    tools_enabled = bool(new.get("tools_enabled"))
    env_desc = (
        f"本地 Ollama `{new['config']['model']}`，双方挂载同名简化检索工具 `rbb_candidates`（非完整 MCP），"
        if tools_enabled
        else f"本地 Ollama `{new['config']['model']}`（无联网工具），"
    )

    lines = [
        "# SKILL.md 规则修订前后对照（同一模型、同一提示、同 seed）",
        "",
        f"- 旧规则版本：`skill_version={old.get('skill_version')}`（数据：`{old_source}`）；新规则版本：`skill_version={new.get('skill_version')}`（数据：`{new_source}`）。",
        f"- 模型均为{env_desc}温度 {new['config']['temperature']}，num_predict={new['config']['num_predict']}，num_ctx={new['config'].get('num_ctx', 12288)}；两组均跑 {new['config']['repeats']} 次重复，seed 配对规则相同（seed_base={new['config'].get('seed_base', '—')}）。",
        *([f"- **样本属性说明**：{set_note}"] if set_note else []),
        "",
        "## 指标三方对比",
        "",
        "| 指标 | 不装技能 baseline（旧轮） | 旧规则装技能 | 新规则装技能 |",
        "|---|---:|---:|---:|",
        *metric_rows(b, s_old, s_new),
        "",
        f"> 注：上表 baseline 列展示旧轮数值；新轮重跑的 baseline 均值为代码行 {b_new['mean_code_lines']}、对口命中 {b_new['relevant_repo_run_pct']}%、交付代理 {b_new['delivered_proxy_pct']}%。",
        "",
        "## 变化解读（按本轮数据自动计算，如实列出改善与退步）",
        "",
        *interpretation_lines(b, s_old, s_new, same=same, total=total, tools_enabled=tools_enabled),
        "",
        "## 逐案例代码行数与交付代理对比",
        "",
        "| 案例 | 代码行：baseline（旧轮） / 旧技能 / 新技能 | 交付代理：baseline（旧轮） / 旧技能 / 新技能 |",
        "|---|---|---|",
    ]
    old_cases = {r["case_id"]: r for r in old["summary"]["per_case"]}
    for r in new["summary"]["per_case"]:
        oc = old_cases.get(r["case_id"], r)
        lines.append(
            f"| {r['label']} | {oc['baseline']['mean_code_lines']} / {oc['skill']['mean_code_lines']} / {r['skill']['mean_code_lines']} "
            f"| {oc['baseline']['delivered_proxy_pct']}% / {oc['skill']['delivered_proxy_pct']}% / {r['skill']['delivered_proxy_pct']}% |"
        )
    lines.append("")
    return "\n".join(lines)


def _resolve_note(new: dict[str, Any], set_note: str) -> str:
    if set_note:
        return set_note
    if new.get("result_kind") == "adapt":
        return ADAPT_SET_NOTE
    return ""


def html_block_for(old: dict[str, Any], new: dict[str, Any], *, set_note: str = "") -> str:
    set_note = _resolve_note(new, set_note)
    s_old = old["summary"]["overall"]["skill"]
    s_new = new["summary"]["overall"]["skill"]
    b_new = new["summary"]["overall"]["baseline"]
    same, total = count_identical_arm(old, new, "baseline")
    esc = html.escape
    pairs = [
        ("对口仓库命中占比", f"{s_old['relevant_repo_run_pct']}%", f"{s_new['relevant_repo_run_pct']}%"),
        ("主动调用检索工具占比", f"{s_old.get('tool_used_pct', 0)}%", f"{s_new.get('tool_used_pct', 0)}%"),
        ("引用不对口仓库次数", str(s_old.get("off_topic_citations", 0)), str(s_new.get("off_topic_citations", 0))),
        ("平均新写代码行数", str(s_old["mean_code_lines"]), str(s_new["mean_code_lines"])),
        ("交付代理（未沙箱验收）", f"{s_old['delivered_proxy_pct']}%", f"{s_new['delivered_proxy_pct']}%"),
        ("平均输入 token（多轮累加）", str(s_old["mean_prompt_tokens"]), str(s_new["mean_prompt_tokens"])),
    ]
    trs = "".join(
        f"<tr><td>{esc(label)}</td><td>{esc(o)}</td><td>{esc(n)}</td></tr>" for label, o, n in pairs
    )
    baseline_note = (
        f"两轮 baseline 组 {same}/{total} 条回复逐字节一致；新轮 baseline 均值：对口 {b_new['relevant_repo_run_pct']}%、代码行 {b_new['mean_code_lines']}、交付代理 {b_new['delivered_proxy_pct']}%。"
    )
    inner = (
        f'<div class="ab-summary" id="ab-compare-results">\n'
        f'  <p>同 12 题同 seed 规则修订前后对照：v{esc(str(old.get("skill_version")))} 规则 → v{esc(str(new.get("skill_version")))} 规则（装技能组对比如下）。</p>\n'
        '  <div class="ab-table-wrap"><table class="ab-table">\n'
        f"    <thead><tr><th>指标（装技能组）</th><th>旧规则 v{esc(str(old.get('skill_version')))}</th><th>新规则 v{esc(str(new.get('skill_version')))}</th></tr></thead>\n"
        f"    <tbody>{trs}</tbody>\n"
        "  </table></div>\n"
        f'  <p class="ab-note"><strong>{esc(baseline_note)}</strong></p>\n'
        + (f'  <p class="ab-note">{esc(set_note)}</p>\n' if set_note else "")
        + '  <p class="ab-note">详细逐案例与完整指标见 <a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/relevance_rules_comparison.md">evals/relevance_rules_comparison.md</a>。</p>\n'
        "</div>"
    )
    return f"{AB_COMPARE_BEGIN}\n{inner}\n{AB_COMPARE_END}"


def markdown_block_for(old: dict[str, Any], new: dict[str, Any], *, set_note: str = "") -> str:
    set_note = _resolve_note(new, set_note)
    md = render_comparison(old, new, set_note=set_note)
    sec = md.split("## 指标三方对比\n", 1)[1].split("## 变化解读", 1)[0].strip()
    note = f"> {set_note}\n\n" if set_note else ""
    return f"{AB_COMPARE_BEGIN}\n{note}{sec}\n{AB_COMPARE_END}"


def check_compare_docs(old: dict[str, Any], new: dict[str, Any], *, set_note: str = "") -> list[str]:
    set_note = _resolve_note(new, set_note)
    errs: list[str] = []
    exp_html = html_block_for(old, new, set_note=set_note).strip()
    exp_md = markdown_block_for(old, new, set_note=set_note).strip()
    import re
    pattern = re.escape(AB_COMPARE_BEGIN) + r"[\s\S]*?" + re.escape(AB_COMPARE_END)
    for name, expected in (("index.html", exp_html), ("docs/EXPERIMENTS.md", exp_md)):
        txt = (ROOT / name).read_text(encoding="utf-8")
        m = re.search(pattern, txt)
        if not m:
            errs.append(f"{name}: missing {AB_COMPARE_BEGIN} block")
        elif m.group(0).strip() != expected:
            errs.append(f"{name}: AB_COMPARE block differs from renderer output")
    return errs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", default=str(ROOT / "evals" / "ab_results_skill_1.3.5.json"))
    parser.add_argument("--new", default=str(ROOT / "evals" / "ab_results.json"))
    parser.add_argument("--out", default=str(ROOT / "evals" / "skill_rules_comparison.md"))
    parser.add_argument("--set-note", default="")
    parser.add_argument("--inject-docs", action="store_true")
    parser.add_argument("--check-docs", action="store_true")
    args = parser.parse_args(argv)
    old = json.loads(Path(args.old).read_text(encoding="utf-8"))
    args.set_note = _resolve_note(json.loads(Path(args.new).read_text(encoding="utf-8")), args.set_note) if not args.set_note else args.set_note
    new = json.loads(Path(args.new).read_text(encoding="utf-8"))
    old_rel = f"evals/{Path(args.old).name}"
    new_rel = f"evals/{Path(args.new).name}"
    if args.inject_docs or args.check_docs:
        if args.check_docs:
            errs = check_compare_docs(old, new, set_note=args.set_note)
            if errs:
                print("FAIL " + "; ".join(errs))
                return 1
            print("PASS AB_COMPARE blocks match renderer on index.html and docs/EXPERIMENTS.md")
            return 0
        idx_p = ROOT / "index.html"
        md_p = ROOT / "docs" / "EXPERIMENTS.md"
        import re
        pat = re.compile(re.escape(AB_COMPARE_BEGIN) + r"[\s\S]*?" + re.escape(AB_COMPARE_END))
        idx_p.write_text(
            pat.sub(lambda _m: html_block_for(old, new, set_note=args.set_note), idx_p.read_text(encoding="utf-8")),
            encoding="utf-8", newline="\n",
        )
        md_p.write_text(
            pat.sub(lambda _m: markdown_block_for(old, new, set_note=args.set_note), md_p.read_text(encoding="utf-8")),
            encoding="utf-8", newline="\n",
        )
        print("OK injected AB_COMPARE blocks into index.html and docs/EXPERIMENTS.md")
        return 0
    Path(args.out).write_text(
        render_comparison(old, new, old_source=old_rel, new_source=new_rel, set_note=args.set_note),
        encoding="utf-8", newline="\n",
    )
    print(f"OK wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
