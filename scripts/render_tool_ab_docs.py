#!/usr/bin/env python3
"""Render and verify Experiment D-9 (MCP retrieval tool ablation) docs blocks.

Writes only between its own RBB markers on index.html and docs/EXPERIMENTS.md
(README.md intentionally stays lean), plus a Markdown report in evals/.
"""

from __future__ import annotations

__version__ = "1.3.17"

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ab_eval  # noqa: E402

BEGIN = "<!-- RBB:AB_TOOL_AB:BEGIN -->"
END = "<!-- RBB:AB_TOOL_AB:END -->"
D8_END = "<!-- RBB:AB_LARGE_MCP:END -->"

RESULT_FILE = ROOT / "evals" / "ab_tool_ab_d9_results.json"
OFFLINE_FILE = ROOT / "evals" / "ab_tool_pool_offline.json"

PAIRS = (
    ("quick", "quick_old", "quick_new"),
    ("skill", "skill_old", "skill_new"),
)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _metrics(data: dict[str, Any], arm: str, oss_only: bool = False) -> dict[str, Any]:
    cases = {c["id"]: c for c in data["cases"]}
    rows = [
        r for r in data["runs"]
        if r["arm"] == arm and (not oss_only or cases[r["case_id"]]["category"] == "oss_available")
    ]
    n = len(rows)
    if not n:
        return {"runs": 0}

    def pct(pred) -> float:
        return round(100.0 * sum(1 for r in rows if pred(r)) / n, 1)

    pt = sum(int(r.get("prompt_tokens") or 0) for r in rows)
    ct = sum(int(r.get("completion_tokens") or 0) for r in rows)
    cand_lats = [
        float(tc.get("mcp_latency_s") or 0)
        for r in rows
        for tc in (r.get("tool_calls") or [])
        if tc.get("name") == "rbb_candidates"
    ]
    cand_calls = len(cand_lats)
    return {
        "runs": n,
        "delivered_pct": pct(lambda r: r.get("delivered_proxy")),
        "pos_rel_pct": pct(lambda r: r.get("has_positive_relevant_repo")),
        "pos_rel_n": sum(1 for r in rows if r.get("has_positive_relevant_repo")),
        "rel_pct": pct(lambda r: r.get("has_relevant_repo")),
        "rel_n": sum(1 for r in rows if r.get("has_relevant_repo")),
        "off_total": sum(len(r.get("off_topic_repos") or []) for r in rows),
        "off_pos": sum(len(r.get("positive_off_topic_repos") or []) for r in rows),
        "nonexist": sum(len(r.get("nonexistent_repos") or []) for r in rows),
        "tool_pct": pct(lambda r: r.get("tool_used")),
        "mean_code_lines": round(sum(float(r.get("code_block_lines") or 0) for r in rows) / n, 2),
        "mean_in": round(pt / n, 2),
        "mean_out": round(ct / n, 2),
        "tok_total_in": pt,
        "tok_total_out": ct,
        "cand_calls": cand_calls,
        "cand_mean_s": round(sum(cand_lats) / cand_calls, 2) if cand_calls else 0.0,
        "empty": sum(1 for r in rows if not (r.get("response_text") or "").strip()),
        "retries": sum(int(r.get("http_retries") or 0) for r in rows),
    }


def _summary_rows(pair_rows: tuple[dict[str, Any], dict[str, Any]]) -> list[tuple[str, str, str]]:
    o, n = pair_rows
    return [
        ("交付代理（未沙箱验收）", f"{o['delivered_pct']}%", f"{n['delivered_pct']}%"),
        ("Reused: 行明确选用对口仓库（确定口径）", f"{o['reused_true_pct']}% ({o['reused_true_n']}/{o['runs']})", f"{n['reused_true_pct']}% ({n['reused_true_n']}/{n['runs']})"),
        ("启发式明确选用对口：全量", f"{o['pos_rel_pct']}% ({o['pos_rel_n']}/{o['runs']})", f"{n['pos_rel_pct']}% ({n['pos_rel_n']}/{n['runs']})"),
        ("提及对口：全量", f"{o['rel_pct']}% ({o['rel_n']}/{o['runs']})", f"{n['rel_pct']}% ({n['rel_n']}/{n['runs']})"),
        ("不对口引用 总数 / 明确误推*", f"{o['off_total']} / {o['off_pos']}", f"{n['off_total']} / {n['off_pos']}"),
        ("非存在引用计数*", str(o["nonexist"]), str(n["nonexist"])),
        ("调用 MCP 工具占比", f"{o['tool_pct']}%", f"{n['tool_pct']}%"),
        ("平均 `rbb_candidates` 工具耗时", f"{o['cand_mean_s']}s", f"{n['cand_mean_s']}s"),
        ("平均输入 / 输出 token（多轮累加）", f"{o['mean_in']} / {o['mean_out']}", f"{n['mean_in']} / {n['mean_out']}"),
        ("平均代码行", f"{o['mean_code_lines']}", f"{n['mean_code_lines']}"),
    ]


def _md_table(rows: list[tuple[str, str, str]]) -> str:
    lines = [
        "| 指标 | 旧 MCP 工具（v1.3.16） | 新 MCP 工具（精简 README 证据版） |",
        "|---|---:|---:|",
    ]
    for label, a, b in rows:
        lines.append(f"| {label} | {a} | {b} |")
    return "\n".join(lines)


def _metrics_for(data: dict[str, Any], arm: str, category: str | None) -> dict[str, Any]:
    cases = {c["id"]: c for c in data["cases"]}
    sub_data = dict(data)
    if category is None:
        sub_data["runs"] = [r for r in data["runs"] if r["arm"] == arm]
    else:
        sub_data["runs"] = [
            r for r in data["runs"]
            if r["arm"] == arm and cases[r["case_id"]]["category"] == category
        ]
    # Reuse _metrics with all-case mapping via a shallow wrapper:
    fake = dict(data, runs=sub_data["runs"])
    fake_cases = {c["id"]: dict(c, category="oss_available") for c in data["cases"]}
    fake["cases"] = [fake_cases[k] for k in sorted(fake_cases)]
    res = _metrics(fake, arm, oss_only=False)
    rx = re.compile(r"(?m)^Reused:\s*`?([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.I)
    res["reused_true_n"] = sum(
        1 for r in sub_data["runs"]
        if any(ab_eval.HUMAN_REPO_RELEVANCE.get((r["case_id"], m.group(1).lower())) is True for m in rx.finditer(r.get("response_text") or ""))
    )
    res["reused_true_pct"] = round(100.0 * res["reused_true_n"] / res["runs"], 1) if res["runs"] else 0.0
    return res


def _pair_metrics(data: dict[str, Any], old_arm: str, new_arm: str) -> tuple[dict[str, Any], dict[str, Any]]:
    return _metrics_for(data, old_arm, None), _metrics_for(data, new_arm, None)


def _load_offline() -> dict[str, Any]:
    return _load(OFFLINE_FILE)


def _offline_md_section() -> str:
    off = _load_offline()
    sm = off["summary"]
    lines = [
        "#### 附：离线纯工具层 12 题冷启动对照（固定 2–3 个英文关键词，直接调生产接口）",
        "",
        (
            "同一台机器冷缓存顺序调用旧 `EvidenceService.discover` 与新 `EvidenceService.discover_agent`（查询词统一为 2–3 个英文词，"
            "不用模型自选查询）。相关标签优先取 `HUMAN_REPO_RELEVANCE` 已有 True/False（无冲突），其余由 README 人工核对核心输入→输出功能。"
        ),
        "",
        "| 指标 | 旧 `discover`（三轮 dossier） | 新 `discover_agent`（README 证据精简版） |",
        "|---|---:|---:|",
        f"| 平均单次检索耗时 | {sm['old_mean_lat_s']}s | {sm['new_mean_lat_s']}s |",
        f"| 平均返回 JSON 体积 | {sm['old_mean_bytes']:,} B | {sm['new_mean_bytes']:,} B |",
        f"| Top-6 人工核对相关仓库总数 / 占比 | {sm['old_rel_total']}/72（{sm['old_cand_precision_pct']}%） | {sm['new_rel_total']}/72（{sm['new_cand_precision_pct']}%） |",
        f"| Top-6 含 ≥1 个相关仓库的题目数 | {sm['old_tasks_with_rel']}/12 | {sm['new_tasks_with_rel']}/12 |",
        f"| 首个相关仓库平均位次（有相关的题内） | 第 {sm['old_mean_first_rel_rank']} 名 | 第 {sm['new_mean_first_rel_rank']} 名 |",
        f"| 明显垃圾/非代码仓库数（政治宣传库、CSS/HTML 空壳） | {sm['old_junk_total']} 个 | {sm['new_junk_total']} 个 |",
        "",
        (
            "**如何理解这组正反对照：** 固定关键词下新工具的 Top-6 相关仓库总数只从 19 微增到 20，含相关仓库题数甚至 10→9（`mobi epub converter` 固定词把 `gryf/ebook-converter` 挤出了前 6），"
            "说明 GitHub 词法检索本身的天花板没有被消除；但首个相关仓库位置更靠前（第 3.6 → 第 2.22 名）、垃圾仓库清零、速度快 3.3 倍、返回小 59%。"
            "D-9 真实模型里 `skill` 臂明确选用大涨，主要来自三点叠加：① README 用法证据让模型能确认功能后写出 `Reused: <owner/repo>` 而不是写 `none fit`"
            "（D-9 `skill_old` OSS 有 9/12 次写 `Reused: none fit` 或 `unverified`，`skill_new` 降到 3/12）；② 包库关联来源直接带来 `mustakimali/csvtosqlite` 等对口小工具；③ 模型按自己的词重试时新工具容错与多池合并更好。"
        ),
        "",
        "完整逐题名单与标签存于 `evals/ab_tool_pool_offline.json`（离线可校验，无需网络）。",
        "",
    ]
    return "\n".join(lines)


def render_markdown_block(d: dict[str, Any]) -> str:
    cfg = d["config"]
    runs = d["runs"]
    pt = sum(int(r.get("prompt_tokens") or 0) for r in runs)
    ct = sum(int(r.get("completion_tokens") or 0) for r in runs)
    empty = sum(1 for r in runs if not (r.get("response_text") or "").strip())
    retries = sum(int(r.get("http_retries") or 0) for r in runs)

    parts = [
        BEGIN,
        "### 实验 D-9 · 只换检索工具、不换提示词：MCP 检索工具消融对照",
        "",
        (
            f"模型 `{cfg['model']}` 通过真实 MCP stdio 调用 `rbb_candidates` / `rbb_verdict` / `rbb_audit`。"
            "在 D-8b 的 6 道冻结样本外题（4 开源 + 2 私有）上，固定提示词不变（`quick` 或 `skill`），只把 `rbb_candidates` 后端换成旧版（v1.3.16）或新版（精简 README 证据 + 包库关联仓库合并 + keep-alive 连接复用）。"
            f"每格 3 次重复（共 {len(runs)} 次真实生成，4 条件均衡混排）：累计输入 **{pt:,}** / 输出 **{ct:,}** token，接口重试 **{retries}** 次，空正文 **{empty}** 次（按未交付计，未剔除重跑）。"
            f"`temperature=1` 网关强制不可锁 seed；所有 OSS 子集指标分母为 12 次/臂。"
        ),
        "",
    ]

    for tag, old_a, new_a in PAIRS:
        p_label = "精简 quick 提示（137 token 规则文本，两臂逐字节相同）" if tag == "quick" else "精简完整技能 SKILL.md（两臂逐字节相同）"
        parts.append(f"#### 提示词固定为 {p_label}")
        parts.append("")
        om, nm = _pair_metrics(d, old_a, new_a)
        parts.append(_md_table(_summary_rows((om, nm))))
        parts.append("")
        parts.append("OSS 开源子集单独统计（每列 n=12）：")
        parts.append("")
        om_o = _metrics_for(d, old_a, "oss_available")
        nm_o = _metrics_for(d, new_a, "oss_available")
        parts.append(_md_table(_summary_rows((om_o, nm_o))))
        parts.append("")

    parts.extend([
        "\n".join(
            [
                "**口径与局限说明：**",
                "- `*明确误推` 与 `非存在引用` 为规则启发式：前者在淘汰理由里提到某仓库也可能计入，会高估；后者绝大多数是 `dict/list`、`heic/heif` 这类代码/格式斜杠词被正则误识别为仓库名，人工抽查未见编造 404 仓库。",
                "- `明确选用对口` 只统计在回复里正面命名并通过人工核对为对口的 GitHub `owner/repo` 仓库。模型有时会正确推荐系统自带命令（如 `sqlite3 .import`、Calibre）或 PyPI 包（如 `pillow-heif`），这些属于合理复用但不计入该口径。",
                "- **人工逐行复核命中语境**：`quick` 两臂启发式命中的 3 次（quick_old 1 次 `lovell/sharp`、quick_new 2 次 `Relex12/Markdown-Table-of-Contents`）原文都是模型决定 Build/自己写的理由句（正则缺少‘不匹配/半成品’等排除词导致误计）——按严格人工口径 `quick_old` 与 `quick_new` 均为 **0/12**。`skill_new` 的 6 次启发式命中全部为正面上游推荐：其中 **5 次**写在 `Reused: <owner/repo>` 行（`mustakimali/csvtosqlite` 2 次、`fdintino/pillow-avif-plugin`、`Relex12/Markdown-Table-of-Contents`、`Alkhasyyatulloh/markdown-toc-generator`），另 **1 次**为 Full-lane 在行动建议里明确给出 `pip install sqlite-utils` 与 `sqlite-utils insert` 导入命令（部分 `Reused:` 行同时也在 Change 里给了 `sqlite3` 等系统自带方案）。",
                "- 私有/定制题各臂交付均为 100%。`skill_new` 在私有题列出更多通用二进制/编码库进候选表并附淘汰理由（`off_total` 包含‘列出后拒绝’），其启发式正面误推口径为 2 次，与旧工具的 1 次接近。",
                "- 样本量小（OSS 子集 12 次/臂），结果用于判断检索工具改造方向是否有效，不夸大统计显著性。原始回复与逐题数据见 `evals/ab_tool_ab_d9_results.json` 与 `evals/ab_tool_ab_report.md`。",
            ]
        ),
        "",
        _offline_md_section(),
        END,
    ])
    return "\n".join(parts) + "\n"


def render_html_block(d: dict[str, Any]) -> str:
    runs = d["runs"]
    pt = sum(int(r.get("prompt_tokens") or 0) for r in runs)
    ct = sum(int(r.get("completion_tokens") or 0) for r in runs)
    empty = sum(1 for r in runs if not (r.get("response_text") or "").strip())
    retries = sum(int(r.get("http_retries") or 0) for r in runs)

    parts = [
        BEGIN,
        '<section class="ab-section" aria-label="检索工具消融对照实验">',
        "  <h3>实验 D-9 · 只换检索工具、不换提示词（MCP 检索消融）</h3>",
        "  <p class=\"ab-note\"><strong>接法与口径：</strong>模型 <code>k2d8-preview</code> 通过真实 MCP stdio 调用 <code>rbb_candidates</code> / <code>rbb_verdict</code> / <code>rbb_audit</code>。"
        "在 D-8b 的 6 道冻结样本外题（4 开源 + 2 私有）上，保持 <code>quick</code> 或 <code>skill</code> 提示词逐字节不变，只把检索工具换成旧版（v1.3.16）或新版（README 用法证据摘要 + 包库关联仓库合并 + keep-alive 连接复用，工具说明随版本自带）。"
        f"4 个条件均衡混排共 <strong>{len(runs)}</strong> 次真实生成（OSS 子集每列 n=12）；累计输入 {pt:,} / 输出 {ct:,} token，接口重试 {retries} 次，空正文 {empty} 次（按未交付计，未剔除重跑）。网关强制 temperature=1。</p>",
    ]
    for tag, old_a, new_a in PAIRS:
        title = "提示词固定为精简 quick（两臂完全相同）" if tag == "quick" else "提示词固定为精简完整技能 SKILL.md（两臂完全相同）"
        om_all, nm_all = _pair_metrics(d, old_a, new_a)
        om_o = _metrics_for(d, old_a, "oss_available")
        nm_o = _metrics_for(d, new_a, "oss_available")
        parts.append(f"  <p class=\"ab-note\"><strong>{html.escape(title)}</strong>（下表为全量 6 题 18 次/列；OSS 4 题 12 次/列单独见文档）：</p>")
        # For homepage show key rows mixing overall + OSS explicit rate cleanly in a compact 5-row table:
        key_rows = [
            ("交付代理（全量）", f"{om_all['delivered_pct']}%", f"{nm_all['delivered_pct']}%"),
            ("Reused: 行明确选用对口（OSS 子集）", f"{om_o['reused_true_pct']}% ({om_o['reused_true_n']}/{om_o['runs']})", f"{nm_o['reused_true_pct']}% ({nm_o['reused_true_n']}/{nm_o['runs']})"),
            ("启发式选用对口（OSS 子集）", f"{om_o['pos_rel_pct']}% ({om_o['pos_rel_n']}/{om_o['runs']})", f"{nm_o['pos_rel_pct']}% ({nm_o['pos_rel_n']}/{nm_o['runs']})"),
            ("提及对口（OSS 子集）", f"{om_o['rel_pct']}% ({om_o['rel_n']}/{om_o['runs']})", f"{nm_o['rel_pct']}% ({nm_o['rel_n']}/{nm_o['runs']})"),
            ("不对口引用（全量 总数/误推*）", f"{om_all['off_total']} / {om_all['off_pos']}", f"{nm_all['off_total']} / {nm_all['off_pos']}"),
            ("平均 rbb_candidates 工具耗时", f"{om_all['cand_mean_s']}s", f"{nm_all['cand_mean_s']}s"),
            ("平均输入 / 输出 token（多轮累加）", f"{om_all['mean_in']} / {om_all['mean_out']}", f"{nm_all['mean_in']} / {nm_all['mean_out']}"),
        ]
        rows_html = ""
        for lbl, a, b in key_rows:
            lbl_h = html.escape(lbl)
            if "rbb_candidates" in lbl_h:
                lbl_h = lbl_h.replace("rbb_candidates", "<code>rbb_candidates</code>")
            rows_html += f"<tr><td>{lbl_h}</td><td>{html.escape(a)}</td><td>{html.escape(b)}</td></tr>"
        parts.append(
            '<div class="ab-table-wrap"><table class="ab-table">'
            "<thead><tr><th>指标</th><th>旧 MCP 工具（v1.3.16）</th><th>新 MCP 工具（精简 README 证据版）</th></tr></thead>"
            f"<tbody>{rows_html}</tbody></table></div>"
        )

    off = _load_offline()
    osm = off["summary"]
    off_rows = [
        ("平均单次检索耗时（冷缓存）", f"{osm['old_mean_lat_s']}s", f"{osm['new_mean_lat_s']}s"),
        ("平均返回 JSON 体积", f"{osm['old_mean_bytes']:,} B", f"{osm['new_mean_bytes']:,} B"),
        ("Top-6 相关候选总数（固定关键词 12 题）", f"{osm['old_rel_total']}/72 ({osm['old_cand_precision_pct']}%)", f"{osm['new_rel_total']}/72 ({osm['new_cand_precision_pct']}%)"),
        ("首个相关仓库平均位次", f"第 {osm['old_mean_first_rel_rank']} 名", f"第 {osm['new_mean_first_rel_rank']} 名"),
        ("明显垃圾/非代码仓库数", f"{osm['old_junk_total']} 个", f"{osm['new_junk_total']} 个"),
    ]
    off_html = "".join(f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td></tr>" for a, b, c in off_rows)
    parts.append("  <p class=\"ab-note\"><strong>附：固定关键词离线纯工具对照</strong>（12 题冷缓存直接调接口，不经模型自选词）：检索快 3.3 倍、返回小 59%、相关仓库更靠前、垃圾仓库清零；但 Top-6 相关总数仅从 19 微增到 20（mobi 固定词丢了 gryf/ebook-converter）。真实模型 skill 臂命中提升主要靠 README 证据让模型敢于确认复用（写 none fit 比例从 9/12 降到 3/12），而非词法检索总数飞跃。</p>")
    parts.append(
        '<div class="ab-table-wrap"><table class="ab-table">'
        "<thead><tr><th>离线工具层指标</th><th>旧 discover</th><th>新 discover_agent</th></tr></thead>"
        f"<tbody>{off_html}</tbody></table></div>"
    )
    parts.append(
        "  <p class=\"ab-note\">*误推与部分非存在计数为规则启发式（淘汰理由提及也可能计入误推；<code>dict/list</code>、<code>heic/heif</code> 等斜杠词组常被误识别为仓库名）。"
        "<code>Reused:</code> 行口径只数模型在三行头里明确写出且人工核对为对口的仓库：skill 新工具 5/12（另有 1 次 Full-lane 明确给出 <code>sqlite-utils</code> 安装导入命令，合计正面推荐 6/12）；"
        "quick 两臂在“启发式选用对口”里的命中（1 次、2 次）经人工逐行核对其实都是决定自己写代码（Build）的理由句，严格人工口径 quick 两臂均为 0/12。模型合理选用系统命令（如 <code>sqlite3</code>）或包库安装项不计入 <code>Reused:</code> 仓库口径。OSS 子集 n=12，样本较小。"
        "完整 OSS 子集表、逐题数据与原始回复见 "
        '<a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/ab_tool_ab_report.md">evals/ab_tool_ab_report.md</a> 和 '
        '<a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/ab_tool_ab_d9_results.json">原始 JSON</a>。</p>'
    )
    parts.extend(["</section>", END])
    return "\n".join(parts) + "\n"


def render_report(d: dict[str, Any]) -> str:
    lines = [
        "# 实验 D-9 · MCP 检索工具消融对照报告",
        "",
        render_markdown_block(d).strip(),
        "",
        "## 逐题命中与引用明细",
        "",
        "| 题目 | 条件 | repeat | 明确选用对口 | 引用仓库 | 代码行 | 输入+输出 token |",
        "|---|---|---:|---|---|---:|---|",
    ]
    for r in d["runs"]:
        cited = "、".join(r.get("cited_repos") or []) or "—"
        lines.append(
            f"| {r['case_id']} | {r['arm']} | {r['repeat']} | {r['has_positive_relevant_repo']} | {cited} | {r['code_block_lines']} | {r['prompt_tokens'] + r['completion_tokens']} |"
        )
    lines.append("")
    return "\n".join(lines)


def _sub_or_insert_after_d8(text: str, block: str) -> str:
    pat = re.compile(re.escape(BEGIN) + r"[\s\S]*?" + re.escape(END))
    if pat.search(text):
        return pat.sub(lambda _m: block.rstrip("\n"), text, count=1)
    pos = text.index(D8_END) + len(D8_END)
    return text[:pos] + "\n\n" + block.rstrip("\n") + "\n" + text[pos:]


def build_artifacts() -> dict[Path, str]:
    d = _load(RESULT_FILE)
    if d.get("mode") != "real_openai_mcp_generation":
        raise ValueError(f"结果文件不是真实 MCP 生成模式：{d.get('mode')}")
    unrev = sum(len(r.get("unreviewed_usable_repos") or []) for r in d["runs"])
    if unrev:
        raise ValueError(f"仍有 {unrev} 个未人工核对可用仓库，拒绝写入文档")

    idx_path = ROOT / "index.html"
    exp_path = ROOT / "docs" / "EXPERIMENTS.md"
    idx_html = idx_path.read_text(encoding="utf-8")
    exp_md = exp_path.read_text(encoding="utf-8")
    return {
        idx_path: _sub_or_insert_after_d8(idx_html, render_html_block(d)).rstrip("\n") + "\n",
        exp_path: _sub_or_insert_after_d8(exp_md, render_markdown_block(d)).rstrip("\n") + "\n",
        ROOT / "evals" / "ab_tool_ab_report.md": render_report(d),
    }


def check_docs() -> list[str]:
    errs: list[str] = []
    expected_map = build_artifacts()
    for path in (ROOT / "index.html", ROOT / "docs" / "EXPERIMENTS.md"):
        pat = re.compile(re.escape(BEGIN) + r"[\s\S]*?" + re.escape(END))
        txt = path.read_text(encoding="utf-8")
        m = pat.search(txt)
        exp_pat = re.compile(re.escape(BEGIN) + r"[\s\S]*?" + re.escape(END))
        em = exp_pat.search(expected_map[path])
        if not m or not em or m.group(0).strip() != em.group(0).strip():
            errs.append(f"{path.name} D-9 block mismatch")
    rep = ROOT / "evals" / "ab_tool_ab_report.md"
    if not rep.exists() or rep.read_text(encoding="utf-8").strip() != expected_map[rep].strip():
        errs.append("evals/ab_tool_ab_report.md mismatch")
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
        print("PASS D-9 blocks match renderer on index.html, docs/EXPERIMENTS.md and report")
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
