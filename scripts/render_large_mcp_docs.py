#!/usr/bin/env python3
"""Render and verify Experiment D-8 (large-model MCP) docs blocks.

Writes only between its own RBB markers on index.html and docs/EXPERIMENTS.md
(README.md intentionally stays lean), plus a combined Markdown report in evals/.
"""

from __future__ import annotations

__version__ = "1.3.18"

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

BEGIN = "<!-- RBB:AB_LARGE_MCP:BEGIN -->"
END = "<!-- RBB:AB_LARGE_MCP:END -->"

RESULT_FILES = (
    ROOT / "evals" / "ab_large_mcp_k2d8_results.json",
    ROOT / "evals" / "ab_large_mcp_k2d8_holdout_results.json",
)

ARM_LABELS = {
    "baseline": "baseline（无提示）",
    "hint": "hint（一句提示）",
    "quick": "quick（精简提示）",
    "skill": "skill（精简版完整技能）",
}


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _arms(data: dict[str, Any]) -> list[str]:
    return list(data.get("config", {}).get("arms") or ["baseline", "hint", "quick", "skill"])


def _totals(data: dict[str, Any]) -> tuple[int, int, int, int, int]:
    runs = data["runs"]
    pt = sum(int(r.get("prompt_tokens") or 0) for r in runs)
    ct = sum(int(r.get("completion_tokens") or 0) for r in runs)
    empty = sum(1 for r in runs if not (r.get("response_text") or "").strip())
    retries = sum(int(r.get("http_retries") or 0) for r in runs)
    return pt, ct, empty, retries, len(runs)


def d_path_name(tag: str) -> str:
    return "ab_large_mcp_k2d8_results.json" if tag == "D-8a" else "ab_large_mcp_k2d8_holdout_results.json"


def render_markdown_block(d_a: dict[str, Any], d_b: dict[str, Any]) -> str:
    parts: list[str] = [
        BEGIN,
        "### 实验 D-8 · 大模型接入真实 MCP 工具对照（Kimi `k2d8-preview` + `python -m mcp.server`）",
        "",
        (
            "模型 `k2d8-preview` 通过 OpenAI 兼容工具调用直连仓库自带 MCP stdio 服务（`python -m mcp.server`，JSON-RPC over stdio），"
            "开放工具固定为 `rbb_candidates`、`rbb_verdict`、`rbb_audit` 三个，四个臂（含 baseline）拿到的工具与工具说明完全一致。"
            "与之前 3B/7B 实验的环境差异：D-8 走完整 MCP 多生态检索服务（GitHub + npm/PyPI/crates 等），不是简化单函数脚本；"
            "工具轮数上限 4（旧实验 2）、单次最大输出 8192 token（旧实验 768），网关强制 `temperature=1`（不能锁 seed 复现）。"
            "因此 D-8 与历史 3B/7B 数值对比只能看趋势，不能当作严格的同条件缩放消融。交付代理仍未做沙箱运行验收。"
        ),
        "",
    ]

    for tag, d, heading in [
        ("D-8a", d_a, "D-8a · D-2 同 12 题四臂对照（8 开源 + 4 私有；同题非纯样本外，skill 为 v1.3.15 瘦身版 4,468 token）"),
        ("D-8b", d_b, "D-8b · 6 道定稿前冻结全新题样本外检验（4 开源 + 2 私有，0 个 ZH_EN_HINTS 触发词，从未参与调参）"),
    ]:
        cfg = d["config"]
        s = d["summary"]["overall"]
        arms = _arms(d)
        pt, ct, empty, retries, n_runs = _totals(d)
        parts.append(f"#### {heading}")
        parts.append("")
        parts.append(
            f"模型 `{cfg['model']}` · 技能版本 `{cfg['skill_version']}` · 共 **{n_runs}** 次真实生成 · "
            f"累计输入 **{pt:,}** / 输出 **{ct:,}** token · 接口层重试 **{retries}** 次 · 空正文返回 **{empty}** 次（按未交付计入，未剔除重跑）。"
        )
        parts.append("")

        header = "| 指标 | " + " | ".join(ARM_LABELS.get(a, a) for a in arms) + " |"
        sep = "|---|" + "---:|" * len(arms)
        rows = [
            ("交付代理（未沙箱验收）", [f"{s[a]['delivered_proxy_pct']}%" for a in arms]),
            ("明确选用对口：全量 / OSS 子集", [f"{s[a]['positive_relevant_repo_run_pct']}% / {s[a]['oss_positive_relevant_repo_run_pct']}%" for a in arms]),
            ("对口提及：OSS 子集", [f"{s[a]['oss_relevant_repo_run_pct']}%" for a in arms]),
            ("不对口引用：总数 / 明确误推（启发式）", [f"{s[a]['off_topic_citations']} / {s[a]['positive_off_topic_citations']}" for a in arms]),
            ("非存在仓库引用计数（多为斜杠词组误匹配）", [str(s[a]["nonexistent_citations"]) for a in arms]),
            ("调用 MCP 工具占比", [f"{s[a]['tool_used_pct']}%" for a in arms]),
            ("平均代码行 / 平均输入 token", [f"{s[a]['mean_code_lines']} / {s[a]['mean_prompt_tokens']}" for a in arms]),
        ]
        parts.append(header)
        parts.append(sep)
        for label, cells in rows:
            parts.append(f"| {label} | " + " | ".join(cells) + " |")
        parts.append("")
        parts.append("| 题目 | 交付 b/h/q/s | 明确选用对口 b/h/q/s | 平均代码行 b/h/q/s |")
        parts.append("|---|---|---|---|")
        for pc in d["summary"].get("per_case", []):
            deliv = " / ".join(f"{pc[a]['delivered_proxy_pct']}%" for a in arms if a in pc)
            rel = " / ".join(f"{pc[a]['positive_relevant_repo_run_pct']}%" for a in arms if a in pc)
            code = " / ".join(str(pc[a]["mean_code_lines"]) for a in arms if a in pc)
            parts.append(f"| {pc['label']} | {deliv} | {rel} | {code} |")
        parts.append("")
        parts.append(f"原始回复逐字保存在 `evals/{d_path_name(tag)}`，人工核对未核对项为 0。")
        parts.append("")

    parts.append(END)
    return "\n".join(parts) + "\n"


def takeaway_text(d_a: dict[str, Any], d_b: dict[str, Any]) -> str:
    sa = d_a["summary"]["overall"]
    sb = d_b["summary"]["overall"]
    return (
        f"核心结果：① 大模型不靠提示词也能写代码——D-8a baseline 交付 {sa['baseline']['delivered_proxy_pct']}%（几乎不用工具 {sa['baseline']['tool_used_pct']}%），"
        f"但明确选用对口开源仓库命中为 {sa['baseline']['oss_positive_relevant_repo_run_pct']}%（hint 也是 {sa['hint']['oss_positive_relevant_repo_run_pct']}%）。"
        f"② 给精简提示 quick 或瘦身版完整技能 skill 后，D-8a 的 OSS 明确选用命中提升到 quick {sa['quick']['oss_positive_relevant_repo_run_pct']}% / skill {sa['skill']['oss_positive_relevant_repo_run_pct']}%，"
        f"但交付略降到 {sa['quick']['delivered_proxy_pct']}%（失败里含多轮工具用完后返回空正文、以及真按 Join 规则只给贡献方案不交脚本的情况，全部保留未删）。"
        f"③ 真正样本外（D-8b 6 道未调参新题）四组交付均为 {sb['baseline']['delivered_proxy_pct']}%，baseline 与 hint 的 OSS 明确选用命中为 0%，"
        f"quick 拿到 {sb['quick']['oss_positive_relevant_repo_run_pct']}%（2/12，真实工具 Gunzinger/imgc-rs、mustakimali/csvtosqlite），瘦身 skill 为 {sb['skill']['oss_positive_relevant_repo_run_pct']}%（thlorenz/doctoc；提及口径 {sb['skill']['oss_relevant_repo_run_pct']}%），"
        f"代价是不对口引用 quick {sb['quick']['off_topic_citations']} 次、skill {sb['skill']['off_topic_citations']} 次（hint 0 次）。样本量小（OSS 子集 12/24 次），结论仍需更大样本复核。"
    )


def _table_rows_html(d: dict[str, Any]) -> str:
    arms = _arms(d)
    s = d["summary"]["overall"]
    labels = {"baseline": "baseline", "hint": "一句 hint", "quick": "精简 quick", "skill": "精简版完整 skill"}
    th = "".join(f"<th>{labels.get(a, a)}</th>" for a in arms)
    rows_def = [
        ("交付代理（未沙箱验收）", lambda g: f"{g['delivered_proxy_pct']}%"),
        ("明确选用对口：全量", lambda g: f"{g['positive_relevant_repo_run_pct']}%"),
        ("明确选用对口：OSS 子集", lambda g: f"{g['oss_positive_relevant_repo_run_pct']}%"),
        ("提及对口：OSS 子集", lambda g: f"{g['oss_relevant_repo_run_pct']}%"),
        ("不对口引用 总数/误推", lambda g: f"{g['off_topic_citations']} / {g['positive_off_topic_citations']}"),
        ("调用 MCP 工具占比", lambda g: f"{g['tool_used_pct']}%"),
        ("平均代码行", lambda g: str(g["mean_code_lines"])),
        ("平均输入 / 输出 token（多轮累加）", lambda g: f"{g['mean_prompt_tokens']} / {g['mean_completion_tokens']}"),
    ]
    body = ""
    for name, fn in rows_def:
        body += f"<tr><td>{html.escape(name)}</td>" + "".join(f"<td>{fn(s[a])}</td>" for a in arms) + "</tr>"
    return f'<div class="ab-table-wrap"><table class="ab-table"><thead><tr><th>指标</th>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def render_html_block(d_a: dict[str, Any], d_b: dict[str, Any]) -> str:
    pt_a, ct_a, empty_a, ret_a, n_a = _totals(d_a)
    pt_b, ct_b, empty_b, ret_b, n_b = _totals(d_b)
    n_a_per = d_a["summary"]["overall"]["baseline"]["runs"]
    n_b_per = d_b["summary"]["overall"]["baseline"]["runs"]
    return (
        f"{BEGIN}\n"
        '<section class="ab-section" aria-label="大模型 MCP 对照实验">\n'
        "  <h3>实验 D-8 · 大模型（Kimi <code>k2d8-preview</code>）接入真实 MCP 工具</h3>\n"
        '  <p class="ab-note"><strong>接法与口径：</strong>模型通过 MCP stdio（<code>python -m mcp.server</code>）真实调用 <code>rbb_candidates</code> / <code>rbb_verdict</code> / <code>rbb_audit</code> 三个工具，'
        "四臂工具完全相同；<code>skill</code> 臂为本仓库 v1.3.15 瘦身后技能（实测注入 4,468 token）。注意与上方本地小模型实验的环境差异：D-8 是完整 MCP 多生态检索（非简化脚本函数）、最多 4 轮工具（旧 2 轮）、输出上限 8192 token（旧 768）、网关强制 temperature=1（不可锁 seed），"
        "因此与小模型旧数值只能比趋势，不能做严格同条件消融。</p>\n"
        f'  <p class="ab-note"><strong>D-8a · D-2 同 12 题</strong>（8 开源 + 4 私有，同题非纯样本外）：每臂 {n_a_per} 次共 {n_a} 次真实生成；累计输入 {pt_a:,} / 输出 {ct_a:,} token，接口重试 {ret_a} 次，空正文返回 {empty_a} 次（未剔除重跑，按未交付计）。</p>\n'
        f"  {_table_rows_html(d_a)}\n"
        f'  <p class="ab-note"><strong>D-8b · 6 道定稿前冻结全新题样本外检验</strong>（4 开源 + 2 私有，从未参与提示词与规则调参）：每臂 {n_b_per} 次共 {n_b} 次真实生成；累计输入 {pt_b:,} / 输出 {ct_b:,} token，接口重试 {ret_b} 次，空正文返回 {empty_b} 次。</p>\n'
        f"  {_table_rows_html(d_b)}\n"
        '  <p class="ab-note">“误推”列为正则上下文启发式判断（在淘汰理由中提及某仓库也可能被误判为正面提及）；非存在计数主要为 <code>dict/list</code>、<code>tree/commit</code>、<code>heic/heif</code> 等代码或格式斜杠词组误匹配。完整原始回复、人工核对标签与逐题数据见 '
        '<a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/ab_large_mcp_report.md">evals/ab_large_mcp_report.md</a> 与 '
        '<a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/ab_large_mcp_k2d8_results.json">原始 JSON</a>。</p>\n'
        "</section>\n"
        f"{END}"
    )


def render_combined_report(d_a: dict[str, Any], d_b: dict[str, Any]) -> str:
    return "# 实验 D-8 · 大模型真实 MCP 对照报告\n\n" + render_markdown_block(d_a, d_b) + "\n"


def _sub_or_insert(text: str, block: str, position_after: str | None = None) -> str:
    pat = re.compile(re.escape(BEGIN) + r"[\s\S]*?" + re.escape(END))
    if pat.search(text):
        return pat.sub(lambda _m: block, text, count=1)
    if position_after:
        pos = text.index(position_after) + len(position_after)
        return text[:pos] + "\n" + block + text[pos:]
    return text.rstrip("\n") + "\n\n" + block + "\n"


def build_artifacts() -> dict[Path, str]:
    d_a = _load(RESULT_FILES[0])
    d_b = _load(RESULT_FILES[1])
    for d in (d_a, d_b):
        if d.get("mode") != "real_openai_mcp_generation":
            raise ValueError(f"结果文件不是真实 MCP 生成模式：{d.get('mode')}")
        unrev = sum(len(r.get("unreviewed_usable_repos") or []) for r in d["runs"])
        if unrev:
            raise ValueError(f"仍有 {unrev} 个未人工核对可用仓库，拒绝写入文档")

    idx_path = ROOT / "index.html"
    exp_path = ROOT / "docs" / "EXPERIMENTS.md"
    idx_html = idx_path.read_text(encoding="utf-8")
    exp_md = exp_path.read_text(encoding="utf-8")

    html_blk = render_html_block(d_a, d_b)
    md_blk = render_markdown_block(d_a, d_b)

    # Insert index block after the main A/B section closing tag (second </section>).
    first_close = idx_html.index("</section>") + len("</section>")
    second_close = idx_html.index("</section>", first_close) + len("</section>")
    new_idx = _sub_or_insert(idx_html, html_blk, position_after=idx_html[second_close - len("</section>"):])
    # Ensure insertion point lands right after second </section>, not after first:
    if BEGIN not in idx_html:
        new_idx = idx_html[:second_close] + "\n" + html_blk + idx_html[second_close:]

    new_exp = _sub_or_insert(exp_md, md_blk)
    return {
        idx_path: new_idx.rstrip("\n") + "\n",
        exp_path: new_exp.rstrip("\n") + "\n",
        ROOT / "evals" / "ab_large_mcp_report.md": render_combined_report(d_a, d_b),
    }


def check_docs() -> list[str]:
    d_a = _load(RESULT_FILES[0])
    d_b = _load(RESULT_FILES[1])
    errs: list[str] = []
    for d in (d_a, d_b):
        if d.get("mode") != "real_openai_mcp_generation":
            errs.append("not real MCP generation mode")
        if any(len(r.get("unreviewed_usable_repos") or []) for r in d["runs"]):
            errs.append("unreviewed usable repos remain")
    pat = re.compile(re.escape(BEGIN) + r"[\s\S]*?" + re.escape(END))
    for path, expected in [
        (ROOT / "index.html", render_html_block(d_a, d_b)),
        (ROOT / "docs" / "EXPERIMENTS.md", render_markdown_block(d_a, d_b)),
    ]:
        txt = path.read_text(encoding="utf-8")
        m = pat.search(txt)
        if not m or m.group(0).strip() != expected.strip():
            errs.append(f"{path.name} block mismatch")
    rep_path = ROOT / "evals" / "ab_large_mcp_report.md"
    if not rep_path.exists() or rep_path.read_text(encoding="utf-8").strip() != render_combined_report(d_a, d_b).strip():
        errs.append("evals/ab_large_mcp_report.md mismatch")
    return errs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inject-docs", action="store_true")
    parser.add_argument("--check-docs", action="store_true")
    args = parser.parse_args(argv)

    if args.check_docs:
        errs = check_docs()
        if errs:
            print("FAIL " + "; ".join(errs))
            return 1
        print("PASS D-8 blocks match renderer on index.html, docs/EXPERIMENTS.md and report")
        return 0

    if args.inject_docs:
        for path, content in build_artifacts().items():
            path.write_text(content, encoding="utf-8", newline="\n")
            print(f"OK wrote {path.relative_to(ROOT)}")
        return 0

    print("Use --inject-docs or --check-docs", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
