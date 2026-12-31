#!/usr/bin/env python3
"""Render and verify Experiment D-9 (MCP retrieval tool ablation) docs blocks.

Writes only between its own RBB markers on index.html and docs/EXPERIMENTS.md
(README.md intentionally stays lean), plus a Markdown report in evals/.
"""

from __future__ import annotations

__version__ = "1.3.23"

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
    # Single source of truth shared with ab_eval.analyze_run: line-anchored Reused: header that
    # excludes explicit non-adoption wording ("不值得装…用系统自带") and matches digit owners.
    res["reused_true_n"] = sum(
        1 for r in sub_data["runs"]
        if ab_eval.reused_relevant_repos(r["case_id"], r.get("response_text") or "")
    )
    res["reused_true_pct"] = round(100.0 * res["reused_true_n"] / res["runs"], 1) if res["runs"] else 0.0
    return res


def _pair_metrics(data: dict[str, Any], old_arm: str, new_arm: str) -> tuple[dict[str, Any], dict[str, Any]]:
    return _metrics_for(data, old_arm, None), _metrics_for(data, new_arm, None)


def _load_offline() -> dict[str, Any]:
    return _load(OFFLINE_FILE)


def _oss_runs(d: dict[str, Any], arm: str) -> list[dict[str, Any]]:
    cases = {c["id"]: c for c in d["cases"]}
    return [
        r for r in d["runs"]
        if r["arm"] == arm and cases[r["case_id"]]["category"] == "oss_available"
    ]


def _reused_lines_matching(r: dict[str, Any], pattern: str) -> bool:
    for line in (r.get("response_text") or "").splitlines():
        m = ab_eval._DECLARED_LINE_RE.match(line)
        if m and re.search(pattern, m.group(1), re.I):
            return True
    return False


def _reused_none_fit_stats(d: dict[str, Any], arm: str) -> tuple[int, int, int]:
    """Return (n, `Reused:` line `none fit` count, `none fit`/`unverified`/`not adopted` count)."""
    runs = _oss_runs(d, arm)
    nf = sum(1 for r in runs if _reused_lines_matching(r, r"none fit"))
    nu = sum(1 for r in runs if _reused_lines_matching(r, r"none fit|unverified|not adopted|无对口"))
    return len(runs), nf, nu


def _sensitivity_intervals(d: dict[str, Any]) -> dict[str, int]:
    """Compute label-sensitivity intervals for strict `Reused:` OSS metric (A-3667 #6).

    Bounds come from explicit documented boundary rules on the current runs, never hardcoded:
    - old_lo = strict hits; old_hi adds runs positively declaring `cyber-anderson/formatix` (GUI vs CLI fit reading).
    - new_lo = strict hits minus mixed-preference runs (positive `Reused:` slug but `Change:` offers built-in
      `sqlite3`/`.import` as an equally good zero-install alternative); new_hi adds line-anchored bare-package
      `Reused: imagoverto` runs not already in strict hits.
    """
    so_runs = _oss_runs(d, "skill_old")
    sn_runs = _oss_runs(d, "skill_new")
    old_strict = {
        i for i, r in enumerate(so_runs)
        if ab_eval.reused_relevant_repos(r["case_id"], r.get("response_text") or "")
    }
    new_strict = {
        i for i, r in enumerate(sn_runs)
        if ab_eval.reused_relevant_repos(r["case_id"], r.get("response_text") or "")
    }
    fmtix_extra = sum(
        1 for i, r in enumerate(so_runs)
        if i not in old_strict
        and "cyber-anderson/formatix" in [t.lower() for t in ab_eval.declared_reused_targets(r.get("response_text") or "")]
    )
    mixed_pref = sum(
        1 for i, r in enumerate(sn_runs)
        if i in new_strict
        and any(
            ln.strip().startswith("Change:") and ("sqlite3" in ln or ".import" in ln)
            for ln in (r.get("response_text") or "").splitlines()
        )
    )
    imago_extra = sum(
        1 for i, r in enumerate(sn_runs)
        if i not in new_strict
        and re.search(r"(?m)^\s*`?reused:\s*`?imagoverto\b", r.get("response_text") or "", re.I)
        and "imagoverto/" not in (r.get("response_text") or "")
    )
    n = len(sn_runs) or len(so_runs)
    return {
        "n": n,
        "old_lo": len(old_strict),
        "old_hi": len(old_strict) + fmtix_extra,
        "old_add": fmtix_extra,
        "new_lo": max(0, len(new_strict) - mixed_pref),
        "new_hi": len(new_strict) + imago_extra,
        "new_deduct": mixed_pref,
        "new_add": imago_extra,
    }


def _sensitivity_conclusion(iv: dict[str, int], *, short: bool = False) -> str:
    if iv["new_lo"] > iv["old_hi"]:
        return "方向一致、幅度对口径敏感" if short else "所有读法下新工具臂均高于旧工具臂，改善方向一致，但幅度对标签口径敏感"
    if iv["new_hi"] > iv["old_lo"]:
        return "部分读法区间重叠、方向对口径敏感" if short else "部分读法下新旧区间存在重叠，结论方向对标签口径敏感"
    return "当前数据各读法下新工具臂未高于旧工具臂"


def _pkg_sourced_reused_repos(d: dict[str, Any], off: dict[str, Any]) -> list[str]:
    pkg_slugs: set[str] = set()
    for t in off.get("per_task") or []:
        for entry in t.get("new_pkgs") or []:
            if isinstance(entry, (list, tuple)) and len(entry) >= 2 and isinstance(entry[1], str) and entry[1].strip():
                pkg_slugs.add(entry[1].strip().lower())
    seen: dict[str, str] = {}
    for r in _oss_runs(d, "skill_new"):
        for slug in ab_eval.reused_relevant_repos(r["case_id"], r.get("response_text") or ""):
            if slug.lower() in pkg_slugs and slug.lower() not in seen:
                seen[slug.lower()] = slug
    return [seen[k] for k in sorted(seen)]


def _mixed_pref_reused_repos(d: dict[str, Any]) -> list[str]:
    seen: dict[str, str] = {}
    for r in _oss_runs(d, "skill_new"):
        text = r.get("response_text") or ""
        repos = ab_eval.reused_relevant_repos(r["case_id"], text)
        if repos and any(
            ln.strip().startswith("Change:") and ("sqlite3" in ln or ".import" in ln)
            for ln in text.splitlines()
        ):
            for slug in repos:
                seen.setdefault(slug.lower(), slug)
    return [seen[k] for k in sorted(seen)]


def _offline_md_section(d: dict[str, Any], off: dict[str, Any] | None = None) -> str:
    off = off if off is not None else _load_offline()
    sm = off["summary"]
    tasks_n = int(sm.get("tasks") or len(off.get("per_task") or []) or 12)
    denom = tasks_n * 6
    speedup = round(sm["old_mean_lat_s"] / sm["new_mean_lat_s"], 1) if sm["new_mean_lat_s"] else None
    byte_cut_pct = round(100.0 * (1 - sm["new_mean_bytes"] / sm["old_mean_bytes"])) if sm["old_mean_bytes"] else 0
    lost_parts: list[str] = []
    for t in off.get("per_task") or []:
        if int(t.get("new_rel_n") or 0) < int(t.get("old_rel_n") or 0):
            lost = sorted({str(x).lower() for x in t.get("old_rel") or []} - {str(x).lower() for x in t.get("new_rel") or []})
            lost_parts.append(f"`{t.get('case_id')}`" + (f"（少了 {', '.join(lost[:2])}）" if lost else ""))
    lost_clause = f"（{'、'.join(lost_parts[:2])} 中原本对口的仓库被挤出前 6）" if lost_parts else ""
    n_oss_so, nf_so, nu_so = _reused_none_fit_stats(d, "skill_old")
    n_oss_sn, nf_sn, nu_sn = _reused_none_fit_stats(d, "skill_new")
    so_m = _metrics_for(d, "skill_old", "oss_available")
    sn_m = _metrics_for(d, "skill_new", "oss_available")
    old_rel_t, new_rel_t = int(sm["old_rel_total"]), int(sm["new_rel_total"])
    if 0 < new_rel_t - old_rel_t <= 3:
        rel_delta = f"只从 {old_rel_t} 微增到 {new_rel_t}"
    elif new_rel_t > old_rel_t:
        rel_delta = f"从 {old_rel_t} 增至 {new_rel_t}"
    elif new_rel_t == old_rel_t:
        rel_delta = f"维持在 {new_rel_t}"
    else:
        rel_delta = f"从 {old_rel_t} 降至 {new_rel_t}"
    old_rank, new_rank = float(sm["old_mean_first_rel_rank"]), float(sm["new_mean_first_rel_rank"])
    rank_verb = "位置更靠前" if new_rank < old_rank else ("位置持平" if new_rank == old_rank else "位置更靠后")
    old_junk, new_junk = int(sm["old_junk_total"]), int(sm["new_junk_total"])
    junk_delta = (
        f"从 {old_junk} 降到 {new_junk}"
        if new_junk < old_junk
        else (f"维持在 {new_junk}" if new_junk == old_junk else f"从 {old_junk} 升至 {new_junk}")
    )
    if speedup is not None and speedup > 1.0:
        speed_clause = f"速度快约 {speedup} 倍、"
    elif speedup is not None and speedup < 1.0:
        speed_clause = f"耗时增至约 {round(1.0 / speedup, 1)} 倍、"
    else:
        speed_clause = ""
    byte_clause = (
        f"返回小约 {byte_cut_pct}%。"
        if byte_cut_pct > 0
        else (f"返回增大约 {abs(byte_cut_pct)}%。" if byte_cut_pct < 0 else "返回体积基本不变。")
    )
    pkg_reused = _pkg_sourced_reused_repos(d, off)
    if pkg_reused:
        pkg_clause = f"② 包库关联来源直接带来 {'、'.join(f'`{s}`' for s in pkg_reused[:2])} 等对口小工具；"
    else:
        pkg_clause = "② 包库关联来源可补充 GitHub 词法搜索之外的候选；"
    if sn_m["reused_true_n"] > so_m["reused_true_n"]:
        skill_lead = "D-9 真实模型里 `skill` 臂明确选用提升，主要来自三点叠加："
    else:
        skill_lead = (
            f"D-9 真实模型里 `skill` 臂明确选用为旧 {so_m['reused_true_n']}/{so_m['runs']} → "
            f"新 {sn_m['reused_true_n']}/{sn_m['runs']}，相关观察包括："
        )
    lines = [
        f"#### 附：离线纯工具层 {tasks_n} 题冷启动对照（固定 2–3 个英文关键词，直接调生产接口）",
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
        f"| Top-6 人工核对相关仓库总数 / 占比 | {sm['old_rel_total']}/{denom}（{sm['old_cand_precision_pct']}%） | {sm['new_rel_total']}/{denom}（{sm['new_cand_precision_pct']}%） |",
        f"| Top-6 含 ≥1 个相关仓库的题目数 | {sm['old_tasks_with_rel']}/{tasks_n} | {sm['new_tasks_with_rel']}/{tasks_n} |",
        f"| 首个相关仓库平均位次（有相关的题内） | 第 {sm['old_mean_first_rel_rank']} 名 | 第 {sm['new_mean_first_rel_rank']} 名 |",
        f"| 明显垃圾/非代码仓库数（政治宣传库、CSS/HTML 空壳） | {sm['old_junk_total']} 个 | {sm['new_junk_total']} 个 |",
        "",
        (
            f"**如何理解这组正反对照：** 固定关键词下新工具的 Top-6 相关仓库总数{rel_delta}，"
            f"含相关仓库题数 {sm['old_tasks_with_rel']}→{sm['new_tasks_with_rel']}{lost_clause}，"
            f"说明 GitHub 词法检索本身的天花板没有被消除；但首个相关仓库{rank_verb}（第 {sm['old_mean_first_rel_rank']} → 第 {sm['new_mean_first_rel_rank']} 名）、"
            f"垃圾仓库{junk_delta}、"
            + speed_clause
            + byte_clause
            + skill_lead
            + "① README 用法证据让模型能确认功能后写出 `Reused: <owner/repo>` 而不是写 `none fit`"
            + f"（按行首 `Reused:` 内容统计：写 `none fit` 的比例 `skill_old` 为 {nf_so}/{n_oss_so}、`skill_new` 为 {nf_sn}/{n_oss_sn}；"
            + f"含 `none fit`/`unverified`/`not adopted` 则为 {nu_so}/{n_oss_so} → {nu_sn}/{n_oss_sn}）；"
            + pkg_clause
            + "③ 模型按自己的词重试时新工具容错与多池合并更好。"
            + f"注：离线 {sm['old_mean_lat_s']}s→{sm['new_mean_lat_s']}s 与 D-9 工具耗时的对比均包含作者本机代理将 GitHub 解析到本地回环、导致旧客户端每次新连接先试 IPv6 `::1` 白等约 2 秒的环境因素。"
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

    qo = _metrics_for(d, "quick_old", "oss_available")
    qn = _metrics_for(d, "quick_new", "oss_available")
    so = _metrics_for(d, "skill_old", "oss_available")
    sn = _metrics_for(d, "skill_new", "oss_available")
    so_all = _metrics_for(d, "skill_old", None)
    sn_all = _metrics_for(d, "skill_new", None)
    so_slugs = sorted({s for r in _oss_runs(d, "skill_old") for s in ab_eval.reused_relevant_repos(r["case_id"], r.get("response_text") or "")})
    sn_slugs = sorted({s for r in _oss_runs(d, "skill_new") for s in ab_eval.reused_relevant_repos(r["case_id"], r.get("response_text") or "")})
    so_list = "、".join(f"`{s}`" for s in so_slugs) or "无"
    sn_list = "、".join(f"`{s}`" for s in sn_slugs) or "无"
    extra_pos = max(0, sn["pos_rel_n"] - sn["reused_true_n"])
    iv = _sensitivity_intervals(d)
    iv_n = iv["n"] or 12
    iv_op = f"{round(100 * iv['old_lo'] / iv_n, 1)}%–{round(100 * iv['old_hi'] / iv_n, 1)}%"
    iv_np = f"{round(100 * iv['new_lo'] / iv_n, 1)}%–{round(100 * iv['new_hi'] / iv_n, 1)}%"
    mixed_repos = _mixed_pref_reused_repos(d)
    mixed_example = f"（如 `{'`、`'.join(mixed_repos[:2])}`）" if mixed_repos else ""
    iv_conclusion = _sensitivity_conclusion(iv, short=False)

    parts.extend([
        "\n".join(
            [
                "**口径与局限说明（含 A3646 复审后的逐行重标勘误）：**",
                "- **勘误重算（数字已更新）**：早期版本 `Reused: 行` 确定口径 `0% → 41.7%（0/12 → 5/12）` 有误：① `csv-into-sqlite` `skill_new` r2 原文写的是 `Reused: mustakimali/csvtosqlite … 但仅 2 stars…不值得为此装 Rust 工具链；下面用系统自带的方案`，属明确拒绝安装，被当成选用计入；② 正则要求 owner 以字母开头，漏识别了 `Reused: 1samyak/jsonl-log-summary`（新工具组 r2 正面选用，已只读核实仓库存在且描述对口并补人工标签 True）；③ `alexander-lee/markdown-github-bear-toc`（旧工具组 r3 明确写在 `Reused:` 行正面选用）因超 3 年未推送 `usable=False` 未进入人工核对，本轮已补人工标签 True 且修正 `analyze_run` 不再让新鲜度过滤吞掉人工确认的对口仓库。",
                f"- **修正后确定口径**：`Reused:` 行锚定行首、排除拒绝安装语境，且与 `ab_eval.declared_reused_targets`/`reused_relevant_repos` 同源计算——`skill` 为 OSS **{so['reused_true_n']}/{so['runs']}（{so['reused_true_pct']}%）→ {sn['reused_true_n']}/{sn['runs']}（{sn['reused_true_pct']}%）**（全量 n={so_all['runs']} 为 {so_all['reused_true_n']}/{so_all['runs']} → {sn_all['reused_true_n']}/{sn_all['runs']}），`quick` 两臂均为 OSS **{qo['reused_true_n']}/{qo['runs']} → {qn['reused_true_n']}/{qn['runs']}**。按当前数据差距为旧 {so['reused_true_n']} 对新 {sn['reused_true_n']}（早期版本曾误写为 0 对 5）。{len(runs)} 条 `response_text` 原文未改动一字，仅重算指标（脚本 `--rescore` 校验 sha256 一致）。",
                f"- **逐行复核正面推荐语境**：`skill` 臂 OSS 严格 `Reused:` 确定选用仓库为旧 [{so_list}]（{so['reused_true_n']}/{so['runs']}）、新 [{sn_list}]（{sn['reused_true_n']}/{sn['runs']}）。启发式明确选用命中为旧 {so['pos_rel_n']}/{so['runs']}、新 {sn['pos_rel_n']}/{sn['runs']}（新工具另有 {extra_pos} 次启发式命中来自 Full-lane 正文推荐而非 `Reused:` 行确定选用）。`quick` 启发式命中为 {qo['pos_rel_n']}/{qo['runs']} 与 {qn['pos_rel_n']}/{qn['runs']}，但严格 `Reused:` 行选用口径为 {qo['reused_true_n']}/{qo['runs']} 与 {qn['reused_true_n']}/{qn['runs']}（启发式命中出现在自写/Build 主决策的拒绝理由或备选提示里）。",
                f"- **标注标准与敏感区间（A-3667 #6）**：确定口径只计行首 `Reused:` 且含 `owner/repo`、无拒绝安装措辞、且人工标签为 `True` 的项。三处边界读法会影响幅度：① `cyber-anderson/Formatix` 虽支持 AVIF→WebP，但属 tkinter 桌面 GUI（topics 含 `desktop-app`/`gui`/`tkinter`，描述写明 `in just a few clicks`），题目要求“命令行命令或 Python 代码”，且模型 r3 给出的 `--from/--to` 参数为其自行猜测（原文自注“若 CLI 参数名不同”），故标 `False`；若按“GUI 工具也可复用”放宽，旧组 +{iv['old_add']}。② `skill_new` 中有 {iv['new_deduct']} 次 `Reused:` 行首正面选库{mixed_example}的同时，`Change:` 又把内置 `sqlite3` 作为零安装平替推荐（区别于 r2 明确写“不值得”而排除），从严剔除混合倾向则新组 −{iv['new_deduct']}。③ `skill_new` 有 {iv['new_add']} 次在 `Reused:` 行只写了包名 `imagoverto`（无 `owner/repo`）：经只读核实 crates.io `imagoverto` 0.2.2 对应 GitHub `veripublica/imagoverto`（纯 Rust AVIF/WebP 转换库与 CLI），GitHub 仓库许可证 AGPL-3.0、1★，且模型原文自注 `license unverified`；确定口径因非 `owner/repo` 格式未计，放宽计包名则新组 +{iv['new_add']}。综合以上读法，当前数据 OSS 确定选用敏感区间为**旧 {iv['old_lo']}–{iv['old_hi']}/{iv_n}（{iv_op}）、新 {iv['new_lo']}–{iv['new_hi']}/{iv_n}（{iv_np}）**——{iv_conclusion}。",
                "- **版本限定**：以上数字来自 **v1.3.17** 检索后端对比 v1.3.16；v1.3.18（及后续版本）对检索层的进一步修正**尚未重跑 D-9 模型实验**，不能把本表直接当成最新代码的效果。",
                "- **样本外与非盲限定**：6 道题相对 `quick`/`skill` 提示词文本是留出集，但在检索重构前已跑过 D-8b 且结果已知，因此**不是对检索工具迭代的严格盲测样本外**；实验整体为**非盲评**（生成与标签核对均未对工具版本设盲）。模型有时合理选用 `sqlite3 .import` 等系统命令或 PyPI 包（如 `pillow-heif`），不计入 GitHub `owner/repo` 口径。",
                "- **速度环境限定**：工具平均耗时（19–20s → 3.7–4.3s）与离线检索加速（21.6s → 6.62s）都包含作者本机代理环境让旧客户端每次新连接先试 `::1` 白等约 2 秒的“连接税”消除收益；在非该代理环境下绝对提速倍数会缩小，README 证据精简与包库并发合并带来的收益仍存在但未经本实验分离量化。",
                "- **可复现脚本与规则说明**：四组均衡混排与新旧 MCP 源码切换脚本已入库：`python scripts/ab_tool_backend_eval.py --old-root <v1.3.16 checkout> --new-root <v1.3.17 checkout> --cases evals/quick_holdout_cases.json --out run.json`（默认 3 次重复共 72 次、固定 shuffle seed 20261230 混排、支持 `--resume` 断点续跑）；纯离线重算用 `python scripts/ab_tool_backend_eval.py --rescore --out evals/ab_tool_ab_d9_results.json`（不调用模型 API、不改 `response_text`）。仓库识别正则已允许数字开头 owner 但排除纯数字比例词（如 `10/12-bit`），启发式正则仍会把 `dict/list`、`heic/heif` 等斜杠词计入 `非存在引用*`，`off_total` 与 `off_pos` 也可能把淘汰理由中的提及算入，解读时需看人工复核说明。",
                "- 私有/定制题各臂交付均为 100%。`skill_new` 在私有题列出更多通用二进制/编码库进候选表并附淘汰理由（`off_total` 包含‘列出后拒绝’）。样本量小（OSS 子集 12 次/臂），且 `temperature=1` 不可锁 seed，结果用于判断方向而非统计显著性证明。",
            ]
        ),
        "",
        _offline_md_section(d),
        END,
    ])
    return "\n".join(parts) + "\n"


def render_html_block(d: dict[str, Any]) -> str:
    runs = d["runs"]
    pt = sum(int(r.get("prompt_tokens") or 0) for r in runs)
    ct = sum(int(r.get("completion_tokens") or 0) for r in runs)
    empty = sum(1 for r in runs if not (r.get("response_text") or "").strip())
    retries = sum(int(r.get("http_retries") or 0) for r in runs)

    cfg = d["config"]
    model_name = html.escape(str(cfg.get("model") or "unknown"))
    parts = [
        BEGIN,
        '<section class="ab-section" aria-label="检索工具消融对照实验">',
        "  <h3>实验 D-9 · 只换检索工具、不换提示词（MCP 检索消融）</h3>",
        f"  <p class=\"ab-note\"><strong>接法与口径：</strong>模型 <code>{model_name}</code> 通过真实 MCP stdio 调用 <code>rbb_candidates</code> / <code>rbb_verdict</code> / <code>rbb_audit</code>。"
        "在 D-8b 的 6 道留出题（4 开源 + 2 私有）上，保持 <code>quick</code> 或 <code>skill</code> 提示词逐字节不变，只把检索工具换成旧版（v1.3.16）或 v1.3.17 新检索后端（README 用法证据摘要 + 包库关联仓库合并 + keep-alive 连接复用）。"
        f"4 个条件均衡混排共 <strong>{len(runs)}</strong> 次真实生成（OSS 子集每列 n=12）；累计输入 {pt:,} / 输出 {ct:,} token，接口重试 {retries} 次，空正文 {empty} 次（按未交付计，未剔除重跑）。网关强制 temperature=1。</p>"
        "  <p class=\"ab-note\"><strong>适用边界（非盲 / 版本 / 速度）：</strong>① 本表数字对应 <strong>v1.3.17</strong> 检索后端，v1.3.18+ 的后续检索修正<strong>未重跑</strong>本实验；"
        "② 6 题对提示词是留出集，但在检索重构前跑过 D-8b 且结果已知，<strong>不是对检索工具的盲测样本外</strong>，实验整体为<strong>非盲评</strong>；"
        "③ 下方工具耗时与离线提速包含作者本机代理导致旧客户端每次新连接白等约 2 秒（IPv6 ::1 回退）的环境因素，其他网络下绝对提速倍数会缩小；"
        "④ 复现脚本见仓库 <code>scripts/ab_tool_backend_eval.py</code>（四组均衡混排 + <code>--rescore</code> 离线重算）。</p>",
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
    n_oss_so, _nf_so, nu_so = _reused_none_fit_stats(d, "skill_old")
    n_oss_sn, _nf_sn, nu_sn = _reused_none_fit_stats(d, "skill_new")
    parts.append(
        f"  <p class=\"ab-note\"><strong>附：固定关键词离线纯工具对照</strong>（{osm['tasks']} 题冷缓存直接调接口，不经模型自选词）："
        f"平均耗时 {osm['old_mean_lat_s']}s→{osm['new_mean_lat_s']}s（含上述本机代理连接税环境因素）、返回体积缩小约 {round(100.0 * (1 - osm['new_mean_bytes'] / osm['old_mean_bytes'])) if osm['old_mean_bytes'] else 0}%、"
        f"首个相关位次第 {osm['old_mean_first_rel_rank']}→第 {osm['new_mean_first_rel_rank']} 名、垃圾仓库 {osm['old_junk_total']}→{osm['new_junk_total']} 个；"
        f"但 Top-6 相关总数仅从 {osm['old_rel_total']} 微增到 {osm['new_rel_total']}（含相关题数 {osm['old_tasks_with_rel']}→{osm['new_tasks_with_rel']}）。"
        f"真实模型 skill 臂命中提升主要靠 README 证据让模型敢于确认复用（行首 <code>Reused:</code> 含 none fit/unverified 等拒绝或未定语的比例为 {nu_so}/{n_oss_so}→{nu_sn}/{n_oss_sn}，口径详见报告），而非词法检索总数飞跃。</p>"
    )
    parts.append(
        '<div class="ab-table-wrap"><table class="ab-table">'
        "<thead><tr><th>离线工具层指标</th><th>旧 discover</th><th>新 discover_agent</th></tr></thead>"
        f"<tbody>{off_html}</tbody></table></div>"
    )
    qo = _metrics_for(d, "quick_old", "oss_available")
    qn = _metrics_for(d, "quick_new", "oss_available")
    so = _metrics_for(d, "skill_old", "oss_available")
    sn = _metrics_for(d, "skill_new", "oss_available")
    iv_html = _sensitivity_intervals(d)
    iv_html_note = _sensitivity_conclusion(iv_html, short=True)
    parts.append(
        "  <p class=\"ab-note\">*误推与部分非存在计数为规则启发式（淘汰理由提及也可能计入误推；<code>dict/list</code>、<code>heic/heif</code> 等斜杠词组常被误识别为仓库名）。"
        f"<code>Reused:</code> 行确定口径逐行排除拒绝语境后重算为 skill 旧 <strong>{so['reused_true_n']}/{so['runs']}</strong> → 新 <strong>{sn['reused_true_n']}/{sn['runs']}</strong>"
        f"（新工具启发式正面选用合计 {sn['pos_rel_n']}/{sn['runs']}，其中非 Reused 行确定口径的正文推荐 {max(0, sn['pos_rel_n'] - sn['reused_true_n'])} 次）。"
        "<strong>勘误说明</strong>：早期展示的 0/12 → 5/12 曾把 skill_new r2 一条“不值得装 Rust 工具链、下面用系统自带方案”的拒绝句误计为选用，并漏算了数字开头 owner 的 <code>1samyak/jsonl-log-summary</code>（新）和超 3 年未推送的 <code>alexander-lee/markdown-github-bear-toc</code>（旧）；现已逐行重标重算，72 条模型原文未改动。"
        f"<strong>标签敏感区间</strong>：考虑 GUI 工具（Formatix）、混合倾向（选库同时推内置 sqlite3）与纯包名（imagoverto）三种边界读法，skill 确定口径 OSS 落在旧 <strong>{iv_html['old_lo']}–{iv_html['old_hi']}/{iv_html['n']}</strong>、新 <strong>{iv_html['new_lo']}–{iv_html['new_hi']}/{iv_html['n']}</strong>，{iv_html_note}（详见报告标注标准）。"
        f"quick 两臂在“启发式选用对口”里的命中（{qo['pos_rel_n']} 次、{qn['pos_rel_n']} 次）经逐行核对均为以自写（Build）为主决策的回复，严格 <code>Reused:</code> 行选用口径 quick 分别为 {qo['reused_true_n']}/{qo['runs']} 与 {qn['reused_true_n']}/{qn['runs']}。模型合理选用系统命令（如 <code>sqlite3</code>）或包库安装项不计入 <code>Reused:</code> 仓库口径。OSS 子集 n={iv_html['n']}，样本较小。"
        "完整 OSS 子集表、逐题数据与原始回复见 "
        '<a href="https://github.com/1-dcjiang/join-before-build/blob/main/evals/ab_tool_ab_report.md">evals/ab_tool_ab_report.md</a> 和 '
        '<a href="https://github.com/1-dcjiang/join-before-build/blob/main/evals/ab_tool_ab_d9_results.json">原始 JSON</a>。</p>'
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
