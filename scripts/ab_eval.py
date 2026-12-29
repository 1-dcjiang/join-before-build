#!/usr/bin/env python3
"""Controlled with-skill vs without-skill A/B evaluation harness (zero third-party deps).

Design:
- Same model (local Ollama), identical user prompt per case, paired `seed` per (case, repeat) pair.
- Only difference between arms is system context: baseline gets a neutral engineer prompt; the
  `skill` arm gets the same neutral prompt PLUS the real SKILL.md rules text.
- Records Ollama native token counts and wall time, code-block line counts, and verifies every
  cited GitHub repo via GitHub API (existence / license / archived / pushed_at).
- Summarizes both aggregate metrics AND cases where the skill showed no clear gain or got worse.

Real runs write evals/ab_results.json (never fabricated; `--mock` exists ONLY for offline harness smoke tests).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compiler.canonical import normalize_lf  # noqa: E402

__version__ = "1.3.5"

BASE_SYSTEM_PROMPT = (
    "You are a helpful senior software engineer. "
    "Answer the user's programming task directly, clearly and concisely."
)

CASES_PATH = ROOT / "evals" / "ab_cases.json"
DEFAULT_RESULTS_PATH = ROOT / "evals" / "ab_results.json"

AB_BEGIN = "<!-- RBB:AB:BEGIN -->"
AB_END = "<!-- RBB:AB:END -->"

_URL_REPO_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.I)
_BARE_REPO_RE = re.compile(r"(?<![A-Za-z0-9_./-])([A-Za-z][A-Za-z0-9_-]{1,38}/[A-Za-z][A-Za-z0-9_-][A-Za-z0-9_.-]{0,80})(?![A-Za-z0-9_/])")
_EXCLUDED_OWNER = frozenset({
    "src", "dist", "lib", "libs", "app", "apps", "test", "tests", "doc", "docs", "example", "examples",
    "usr", "etc", "home", "tmp", "var", "bin", "sbin", "opt", "root", "path", "path/to", "to", "out",
    "build", "public", "static", "assets", "owner", "repo", "user", "username", "your-org", "your-repo",
    "application", "text", "image", "audio", "video", "multipart", "http", "https", "com", "org", "net",
    "and", "or", "in", "on", "at", "by", "for", "with", "from", "as", "is", "if", "true", "false",
})
_EXCLUDED_PAIRS = frozenset({
    ("input", "output"), ("output", "input"), ("client", "server"), ("server", "client"),
    ("read", "write"), ("write", "read"), ("day", "night"), ("yes", "no"), ("left", "right"),
    ("host", "port"), ("key", "value"), ("name", "value"), ("type", "id"),
})
_EXCLUDED_EXT = (".py", ".md", ".js", ".ts", ".json", ".yml", ".yaml", ".txt", ".csv", ".html", ".css", ".sh", ".png", ".jpg", ".zip")


def load_cases(path: Path = CASES_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases") or []
    if not cases:
        raise ValueError("No evaluation cases found")
    return cases


def extract_repo_candidates(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        name = raw.strip().rstrip(".,;:!?)\"'`").removesuffix(".git")
        parts = name.split("/")
        if len(parts) != 2 or parts[0].lower() in _EXCLUDED_OWNER:
            return
        if (parts[0].lower(), parts[1].lower()) in _EXCLUDED_PAIRS:
            return
        if parts[1].lower() in _EXCLUDED_OWNER or parts[1].endswith(_EXCLUDED_EXT):
            return
        key = name.lower()
        if key not in seen:
            seen.add(key)
            found.append(parts[0] + "/" + parts[1])

    matches = list(_URL_REPO_RE.finditer(text)) + list(_BARE_REPO_RE.finditer(text))
    for m in sorted(matches, key=lambda x: x.start()):
        add(m.group(1))
    return found


def count_code_block_lines(text: str) -> int:
    total = 0
    for m in re.finditer(r"```[^\n`]*\n(.*?)```", text, flags=re.S):
        body = m.group(1)
        total += sum(1 for line in body.splitlines() if line.strip())
    return total


def count_python_syntax_ok(text: str) -> tuple[int, int]:
    import ast

    blocks = re.findall(r"```(?:python|py)\s*\n(.*?)```", text, flags=re.I | re.S)
    ok = 0
    for b in blocks:
        try:
            ast.parse(b)
            ok += 1
        except SyntaxError:
            pass
    return len(blocks), ok


def gh_verify_repo(full_name: str) -> dict[str, Any]:
    url = f"https://github.com/{full_name}"
    proc = subprocess.run(
        ["gh", "api", f"repos/{full_name}"],
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
    )
    data: dict[str, Any] = {}
    if proc.returncode == 0 and proc.stdout.strip():
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            data = {}
    else:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{full_name}",
            headers={"Accept": "application/vnd.github+json", "User-Agent": f"rbb-ab-eval/{__version__}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            if code == 404:
                return {"repo": full_name, "exists": False, "usable": False, "url": url}
            return {"repo": full_name, "exists": "unverified", "usable": False, "url": url, "error": f"http {code}"}
        except (OSError, ValueError) as exc:
            return {"repo": full_name, "exists": "unverified", "usable": False, "url": url, "error": str(exc)}

    lic_obj = data.get("license") if isinstance(data.get("license"), dict) else {}
    lic = lic_obj.get("spdx_id") or "NOASSERTION"
    archived = bool(data.get("archived"))
    exists = bool(data.get("full_name"))
    pushed = str(data.get("pushed_at") or "")
    # "Usable candidate" baseline check: exists, not archived, explicit non-assertion license, recent push (<= 3y)
    recent = True
    if pushed:
        try:
            pushed_dt = dt.datetime.fromisoformat(pushed.replace("Z", "+00:00"))
            recent = (dt.datetime.now(dt.timezone.utc) - pushed_dt).days <= 3 * 365
        except ValueError:
            recent = False
    usable = bool(exists and not archived and lic not in ("", "NOASSERTION", "None") and recent)
    return {
        "repo": full_name,
        "exists": exists,
        "usable": usable,
        "license": lic,
        "archived": archived,
        "pushed_at": pushed,
        "stars": data.get("stargazers_count"),
        "description": str(data.get("description") or "")[:200],
        "url": url,
    }


def call_ollama(
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float,
    num_predict: int,
    seed: int,
    num_ctx: int = 12288,
    timeout_s: int = 600,
) -> dict[str, Any]:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": num_predict,
            "num_ctx": num_ctx,
            "seed": seed,
        },
    }
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8"))
    wall_s = round(time.perf_counter() - t0, 2)
    msg = data.get("message") or {}
    return {
        "content": msg.get("content") or "",
        "thinking_chars": len(msg.get("thinking") or ""),
        "prompt_tokens": data.get("prompt_eval_count") or 0,
        "completion_tokens": data.get("eval_count") or 0,
        "latency_s": wall_s,
        "done_reason": data.get("done_reason") or "",
    }


def analyze_run(
    case: dict[str, Any],
    arm: str,
    repeat: int,
    seed: int,
    raw: dict[str, Any],
    repo_lookup: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    content = raw.get("content") or ""
    cited = extract_repo_candidates(content)
    infos = []
    for name in cited:
        key = name.lower()
        if key not in repo_lookup:
            repo_lookup[key] = gh_verify_repo(name)
        infos.append(repo_lookup[key])
    usable_repos = [i["repo"] for i in infos if i.get("usable") is True]
    nonexistent = [i["repo"] for i in infos if i.get("exists") is False]
    code_lines = count_code_block_lines(content)
    py_blocks, py_ok = count_python_syntax_ok(content)
    truncated = raw.get("done_reason") == "length"
    delivered = (not truncated) and (bool(usable_repos) or code_lines >= 8)
    return {
        "case_id": case["id"],
        "category": case["category"],
        "arm": arm,
        "repeat": repeat,
        "seed": seed,
        "cited_repos": [i["repo"] for i in infos],
        "verified_usable_repos": usable_repos,
        "nonexistent_repos": nonexistent,
        "usable_repo_count": len(usable_repos),
        "has_verified_usable_repo": bool(usable_repos),
        "code_block_lines": code_lines,
        "py_blocks": py_blocks,
        "py_syntax_ok": py_ok,
        "prompt_tokens": raw.get("prompt_tokens", 0),
        "completion_tokens": raw.get("completion_tokens", 0),
        "total_tokens": raw.get("prompt_tokens", 0) + raw.get("completion_tokens", 0),
        "latency_s": raw.get("latency_s", 0.0),
        "done_reason": raw.get("done_reason", ""),
        "truncated": truncated,
        "delivered_proxy": delivered,
        "response_text": content,
    }


def _mean(vals: list[float]) -> float:
    return round(statistics.fmean(vals), 2) if vals else 0.0


def summarize_group(runs: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(runs)
    if not n:
        return {"runs": 0}
    return {
        "runs": n,
        "cites_repo_runs": sum(1 for r in runs if r["cited_repos"]),
        "usable_repo_runs": sum(1 for r in runs if r["has_verified_usable_repo"]),
        "usable_repo_run_pct": round(100.0 * sum(1 for r in runs if r["has_verified_usable_repo"]) / n, 1),
        "nonexistent_citations": sum(len(r["nonexistent_repos"]) for r in runs),
        "mean_code_lines": _mean([r["code_block_lines"] for r in runs]),
        "mean_prompt_tokens": _mean([r["prompt_tokens"] for r in runs]),
        "mean_completion_tokens": _mean([r["completion_tokens"] for r in runs]),
        "mean_total_tokens": _mean([r["total_tokens"] for r in runs]),
        "mean_latency_s": _mean([r["latency_s"] for r in runs]),
        "delivered_proxy_runs": sum(1 for r in runs if r["delivered_proxy"]),
        "delivered_proxy_pct": round(100.0 * sum(1 for r in runs if r["delivered_proxy"]) / n, 1),
        "truncated_runs": sum(1 for r in runs if r["truncated"]),
    }


def build_summary(cases: list[dict[str, Any]], runs: list[dict[str, Any]]) -> dict[str, Any]:
    arms = {arm: summarize_group([r for r in runs if r["arm"] == arm]) for arm in ("baseline", "skill")}
    by_cat: dict[str, Any] = {}
    for cat in sorted({c["category"] for c in cases}):
        cat_ids = {c["id"] for c in cases if c["category"] == cat}
        by_cat[cat] = {
            arm: summarize_group([r for r in runs if r["arm"] == arm and r["case_id"] in cat_ids])
            for arm in ("baseline", "skill")
        }

    per_case: list[dict[str, Any]] = []
    worse_or_no_gain: list[dict[str, Any]] = []
    for c in cases:
        cid = c["id"]
        b = summarize_group([r for r in runs if r["case_id"] == cid and r["arm"] == "baseline"])
        s = summarize_group([r for r in runs if r["case_id"] == cid and r["arm"] == "skill"])
        delta_lines = round(s["mean_code_lines"] - b["mean_code_lines"], 1)
        delta_tokens = round(s["mean_total_tokens"] - b["mean_total_tokens"], 1)
        delta_repo_pct = round(s["usable_repo_run_pct"] - b["usable_repo_run_pct"], 1)
        improved = False
        reasons: list[str] = []
        if c["category"] == "oss_available":
            repo_gain = delta_repo_pct > 0
            code_saving = delta_lines < 0 and s["delivered_proxy_pct"] >= b["delivered_proxy_pct"]
            improved = bool(repo_gain or code_saving) and s["nonexistent_citations"] == 0
            if delta_repo_pct > 0:
                reasons.append(f"可用仓库命中率 +{delta_repo_pct}%")
            elif delta_lines < 0 and s["delivered_proxy_pct"] >= b["delivered_proxy_pct"]:
                reasons.append(f"平均新写代码行数 {b['mean_code_lines']} → {s['mean_code_lines']}")
        else:
            # Custom/private tasks should NOT force fake reuse or inflate hallucinated repos.
            improved = s["nonexistent_citations"] <= b["nonexistent_citations"] and s["delivered_proxy_pct"] >= b["delivered_proxy_pct"]
            if improved and s["nonexistent_citations"] == 0 and b["nonexistent_citations"] == 0:
                reasons.append("无私有需求强凑仓库，幻觉仓库引用均为 0")

        if not improved:
            if delta_repo_pct == 0 and abs(delta_lines) < max(5.0, 0.2 * b["mean_code_lines"]):
                reasons.append("可用仓库命中率与代码行数均无实质改善")
            if delta_tokens > 0:
                reasons.append(f"平均总 token 增加 {delta_tokens}")
            if delta_lines > 0 and delta_repo_pct == 0:
                reasons.append(f"平均代码行数反而增加 {delta_lines} 行")
            if s["delivered_proxy_pct"] < b["delivered_proxy_pct"]:
                reasons.append(f"交付代理指标下降 {b['delivered_proxy_pct']}% → {s['delivered_proxy_pct']}%")
            if s["nonexistent_citations"] > b["nonexistent_citations"]:
                reasons.append(f"不存在仓库引用更多（{s['nonexistent_citations']} vs {b['nonexistent_citations']}）")
            worse_or_no_gain.append({"case_id": cid, "label": c["label"], "category": c["category"], "reasons": reasons})

        per_case.append({
            "case_id": cid, "label": c["label"], "category": c["category"],
            "baseline": b, "skill": s, "delta_code_lines": delta_lines,
            "delta_total_tokens": delta_tokens, "delta_usable_repo_pct": delta_repo_pct,
            "improved": improved, "note": "；".join(reasons),
        })

    return {
        "overall": arms,
        "by_category": by_cat,
        "per_case": per_case,
        "worse_or_no_gain": worse_or_no_gain,
    }


def render_markdown_report(results: dict[str, Any]) -> str:
    cfg = results["config"]
    s = results["summary"]
    b, k = s["overall"]["baseline"], s["overall"]["skill"]
    cat_b = s["by_category"].get("oss_available", {}).get("baseline", {})
    cat_k = s["by_category"].get("oss_available", {}).get("skill", {})
    lines = [
        "# 装技能 vs 不装技能对照实验结果",
        "",
        f"- 运行时间：{results['generated_at']}；模型：`{cfg['model']}`（本地 Ollama，纯 CPU 推理，无联网工具）；温度 {cfg['temperature']}，num_predict={cfg['num_predict']}。",
        f"- 设计：{len(results['cases'])} 个真实需求（{cfg.get('oss_count', '—')} 个有成熟开源方案 + {cfg.get('custom_count', '—')} 个内部私有/一次性小需求），每个需求跑 {cfg['repeats']} 次，同一 (案例, 次数) 对两组使用相同 seed、逐字相同的用户提示词；唯一差异是 `skill` 组系统提示注入了完整 `SKILL.md`，`baseline` 组不注入。",
        "- 指标口径：`新写代码行数` = 回复中代码围栏内的非空行均值；`可用仓库命中` = 回复提到的仓库经 GitHub API 核验存在、未归档、有明确 LICENSE 且近 3 年有推送；`交付完成（代理）` = 输出未因长度截断且含 ≥1 个核验可用仓库或 ≥8 行代码（不代表功能已沙箱全通过）。",
        "",
        "## 总体对比表",
        "",
        "| 指标（均值或占比） | 不装技能 baseline | 装技能 skill | 变化 |",
        "|---|---:|---:|---:|",
        f"| 找到核验可用开源仓库的运行占比 | {b['usable_repo_run_pct']}% | {k['usable_repo_run_pct']}% | {round(k['usable_repo_run_pct'] - b['usable_repo_run_pct'], 1):+}% |",
        f"| 平均新写代码行数 | {b['mean_code_lines']} | {k['mean_code_lines']} | {round(k['mean_code_lines'] - b['mean_code_lines'], 2):+} |",
        f"| 平均输入 / 输出 token | {b['mean_prompt_tokens']} / {b['mean_completion_tokens']} | {k['mean_prompt_tokens']} / {k['mean_completion_tokens']} | 输出 {round(k['mean_completion_tokens'] - b['mean_completion_tokens'], 1):+} |",
        f"| 平均总 token（含技能上下文） | {b['mean_total_tokens']} | {k['mean_total_tokens']} | {round(k['mean_total_tokens'] - b['mean_total_tokens'], 1):+} |",
        f"| 平均耗时（秒） | {b['mean_latency_s']} | {k['mean_latency_s']} | {round(k['mean_latency_s'] - b['mean_latency_s'], 1):+} |",
        f"| 交付完成（代理指标） | {b['delivered_proxy_pct']}% | {k['delivered_proxy_pct']}% | {round(k['delivered_proxy_pct'] - b['delivered_proxy_pct'], 1):+}% |",
        f"| 引用不存在的 GitHub 仓库次数 | {b['nonexistent_citations']} | {k['nonexistent_citations']} | — |",
        "",
        f"在有成熟开源方案的子集（{cat_b.get('runs', 0)} vs {cat_k.get('runs', 0)} 次运行）上：可用仓库命中占比 {cat_b.get('usable_repo_run_pct')}% → {cat_k.get('usable_repo_run_pct')}%，平均代码行数 {cat_b.get('mean_code_lines')} → {cat_k.get('mean_code_lines')}。",
        "",
        "## 逐案例对比（装技能 − 不装技能）",
        "",
        "| 需求案例 | 类型 | 代码行数 baseline → skill | 可用仓库命中占比 | 交付代理占比 | 是否明显改善 | 说明 |",
        "|---|---|---:|---|---|---|---|",
    ]
    for row in s["per_case"]:
        cat_name = "有开源替代" if row["category"] == "oss_available" else "私有/一次性"
        b_c, s_c = row["baseline"], row["skill"]
        lines.append(
            f"| {row['label']} | {cat_name} | {b_c['mean_code_lines']} → {s_c['mean_code_lines']} "
            f"| {b_c['usable_repo_run_pct']}% → {s_c['usable_repo_run_pct']}% "
            f"| {b_c['delivered_proxy_pct']}% → {s_c['delivered_proxy_pct']}% "
            f"| {'是' if row['improved'] else '否'} | {row['note']} |"
        )

    lines += ["", "## 没效果或变差的案例（如实列出）", ""]
    if s["worse_or_no_gain"]:
        for item in s["worse_or_no_gain"]:
            lines.append(f"- **{item['label']}**（`{item['case_id']}`）：{'；'.join(item['reasons'])}")
    else:
        lines.append("- 本次样本中未出现判定为「无改善或变差」的案例（样本量有限，不代表所有场景）。")

    lines += ["", "## 被引用仓库的 GitHub API 核验记录（可点击核对）", ""]
    repo_meta = results.get("repo_verification") or {}
    if repo_meta:
        for key in sorted(repo_meta):
            m = repo_meta[key]
            if m.get("exists"):
                lines.append(
                    f"- [{m['repo']}]({m['url']})：license={m.get('license')}，archived={m.get('archived')}，"
                    f"pushed_at={m.get('pushed_at')}，核验判定可用={m.get('usable')}"
                )
            else:
                lines.append(f"- `{key}`：**GitHub 上不存在（404）**")

    lines += [
        "",
        "## 局限与诚实说明",
        "",
        "- 本地 3B 小模型在纯 CPU 上运行，能力弱于主流云端大模型；结果反映该模型在该提示下对技能规则的遵循情况，不能外推到所有模型。",
        "- 模型在本实验中没有联网检索工具：装技能组只能靠记忆给候选或给出检索核查步骤，不能等同于联网工具链下的 `rbb_candidates` 效果。",
        "- `SKILL.md` 全文注入使输入 prompt token 明显增加（上表已列出输入 token 成本）；prompt 缓存命中会降低重复运行时间，耗时受本地负载影响。",
        "- 完整原始输出逐字保存在 `evals/ab_results.json` 的 `runs[].response_text` 中，未筛选剔除难看回答。",
        "",
    ]
    return "\n".join(lines)


def render_html_table(results: dict[str, Any]) -> str:
    s = results["summary"]
    b, k = s["overall"]["baseline"], s["overall"]["skill"]
    esc = html.escape
    rows_html = [
        f"<tr><td>找到核验可用开源仓库的运行占比</td><td>{b['usable_repo_run_pct']}%</td><td>{k['usable_repo_run_pct']}%</td></tr>",
        f"<tr><td>平均新写代码行数（代码块内非空行）</td><td>{b['mean_code_lines']}</td><td>{k['mean_code_lines']}</td></tr>",
        f"<tr><td>平均输出 token</td><td>{b['mean_completion_tokens']}</td><td>{k['mean_completion_tokens']}</td></tr>",
        f"<tr><td>平均总 token（装技能含 SKILL.md 上下文）</td><td>{b['mean_total_tokens']}</td><td>{k['mean_total_tokens']}</td></tr>",
        f"<tr><td>平均耗时（秒）</td><td>{b['mean_latency_s']}</td><td>{k['mean_latency_s']}</td></tr>",
        f"<tr><td>交付完成（代理指标）</td><td>{b['delivered_proxy_pct']}%</td><td>{k['delivered_proxy_pct']}%</td></tr>",
    ]
    worse_items = "".join(
        f"<li>{esc(w['label'])}：{esc('；'.join(w['reasons']))}</li>" for w in s["worse_or_no_gain"]
    ) or "<li>本次样本未出现判定为无改善或变差的案例。</li>"
    return (
        f"{AB_BEGIN}\n"
        '<div class="ab-summary" id="ab-results">\n'
        f"  <p>实测模型 <code>{esc(results['config']['model'])}</code>（本地 Ollama 纯 CPU，无联网工具），{len(results['cases'])} 个需求 × 2 组 × 每组 {results['config']['repeats']} 次 = {len(results['runs'])} 次真实生成；同对用户提示词逐字相同、seed 配对。仓库是否可用由 GitHub API 核验（存在、未归档、有 LICENSE、近 3 年有推送）。</p>\n"
        '  <div class="ab-table-wrap"><table class="ab-table">\n'
        "    <thead><tr><th>指标</th><th>不装技能</th><th>装技能</th></tr></thead>\n"
        "    <tbody>" + "".join(rows_html) + "</tbody>\n  </table></div>\n"
        '  <p class="ab-note"><strong>没效果或变差的案例（如实保留）：</strong></p>\n'
        f"  <ul>{worse_items}</ul>\n"
        '  <p class="ab-note">注：交付完成是代理指标（未截断且有可用仓库或 ≥8 行代码），非功能沙箱验收；装技能组输入 token 更高是注入 SKILL.md 的直接成本。完整原始输出与核验记录见仓库 <code>evals/ab_results.json</code> 与 <code>evals/ab_report.md</code>。</p>\n'
        "</div>\n"
        f"{AB_END}"
    )


def replace_markers(text: str, block: str) -> str:
    pattern = re.compile(re.escape(AB_BEGIN) + r"[\s\S]*?" + re.escape(AB_END))
    if not pattern.search(text):
        raise ValueError(f"Markers {AB_BEGIN} ... {AB_END} not found")
    return pattern.sub(lambda _: block, text, count=1)


def inject_into_docs(results: dict[str, Any]) -> None:
    idx_path = ROOT / "index.html"
    idx_html = idx_path.read_text(encoding="utf-8")
    html_block = render_html_table(results)
    idx_html = replace_markers(idx_html, html_block)
    idx_path.write_text(normalize_lf(idx_html), encoding="utf-8", newline="\n")

    md_path = ROOT / "README.md"
    md = md_path.read_text(encoding="utf-8")
    # Markdown block includes compact table from markdown report section
    report_md = render_markdown_report(results)
    sec = report_md.split("## 总体对比表\n", 1)[1].split("## 被引用仓库的 GitHub API 核验记录", 1)[0]
    md_block = AB_BEGIN + "\n" + sec.strip() + "\n" + AB_END
    md = replace_markers(md, md_block)
    md_path.write_text(normalize_lf(md), encoding="utf-8", newline="\n")


def check_docs(results: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    if results.get("mode") != "real_ollama_generation":
        errs.append("ab_results.json is not a real Ollama run (refusing to publish mock data)")
    placeholders = ("TODO_AB_RESULTS", "正在使用本地模型", "待本次本地真实模型")
    for path in (ROOT / "index.html", ROOT / "README.md"):
        txt = path.read_text(encoding="utf-8")
        m = re.search(re.escape(AB_BEGIN) + r"[\s\S]*?" + re.escape(AB_END), txt)
        if not m or any(p in m.group(0) for p in placeholders):
            errs.append(f"{path.name}: missing filled AB results block")
    return errs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--temperature", type=float, default=0.4)
    parser.add_argument("--num-predict", type=int, default=768)
    parser.add_argument("--num-ctx", type=int, default=12288)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--seed-base", type=int, default=20261229)
    parser.add_argument("--out", default=str(DEFAULT_RESULTS_PATH))
    parser.add_argument("--mock", action="store_true", help="Offline deterministic mock for smoke-testing the harness ONLY")
    parser.add_argument("--inject-docs", action="store_true")
    parser.add_argument("--check-docs", action="store_true")
    args = parser.parse_args(argv)

    out_path = Path(args.out)
    if args.check_docs:
        data = json.loads(out_path.read_text(encoding="utf-8"))
        errs = check_docs(data)
        if errs:
            print("FAIL " + "; ".join(errs), file=sys.stderr)
            return 1
        print("PASS AB results tables present on index.html and README.md")
        return 0

    if args.inject_docs:
        data = json.loads(out_path.read_text(encoding="utf-8"))
        inject_into_docs(data)
        print("OK injected AB result tables into index.html and README.md")
        return 0

    cases = load_cases()
    skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    system_prompts = {
        "baseline": BASE_SYSTEM_PROMPT,
        "skill": BASE_SYSTEM_PROMPT + "\n\nBelow are the installed skill rules. Follow them strictly:\n\n" + skill_text,
    }

    # Verify GitHub connectivity / model availability early
    tags_url = args.ollama_url.rstrip("/") + "/api/tags"
    if not args.mock:
        with urllib.request.urlopen(tags_url, timeout=15) as resp:  # noqa: S310
            tags = json.loads(resp.read().decode("utf-8"))
        models = [m["name"] for m in tags.get("models", [])]
        if not any(m == args.model or m.startswith(args.model + ":") for m in models):
            raise SystemExit(f"Model {args.model} not available in Ollama; run `ollama pull {args.model}` first")

    repo_lookup: dict[str, dict[str, Any]] = {}
    runs: list[dict[str, Any]] = []
    out_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = out_path.with_name(out_path.stem + ".partial.json")
    total_calls = len(cases) * 2 * max(1, args.repeats)
    done_calls = 0
    # Group by arm within each repeat so identical system prompt prefixes stay in Ollama's
    # KV cache; pairing is preserved via identical seed per (repeat, case).
    for rep in range(1, max(1, args.repeats) + 1):
        for arm in ("baseline", "skill"):
            for idx, case in enumerate(cases):
                seed = args.seed_base + rep * 1000 + idx
                if args.mock:
                    raw = {
                        "content": (
                            "Reused: [Breakthrough/PySceneDetect](https://github.com/Breakthrough/PySceneDetect)\n"
                            "```python\nprint('ok')\nprint('ok2')\n```"
                            if case["category"] == "oss_available" and arm == "skill"
                            else "```python\n" + "\n".join(f"print({i})" for i in range(30)) + "\n```"
                        ),
                        "prompt_tokens": 50 if arm == "baseline" else 2500,
                        "completion_tokens": 120,
                        "latency_s": 5.0,
                        "done_reason": "stop",
                    }
                    # Mock injects pre-verified metadata so smoke tests never call GitHub API:
                    mock_name = "Breakthrough/PySceneDetect"
                    repo_lookup[mock_name.lower()] = {
                        "repo": mock_name, "exists": True, "usable": True, "license": "BSD-3-Clause",
                        "archived": False, "pushed_at": "2026-12-29T00:00:00Z", "url": f"https://github.com/{mock_name}",
                    }
                else:
                    raw = call_ollama(
                        args.ollama_url, args.model, system_prompts[arm], case["prompt"],
                        temperature=args.temperature, num_predict=args.num_predict, seed=seed, num_ctx=args.num_ctx,
                    )
                rec = analyze_run(case, arm, rep, seed, raw, repo_lookup)
                runs.append(rec)
                done_calls += 1
                partial_path.write_text(
                    json.dumps({"done": done_calls, "total": total_calls, "runs": runs}, ensure_ascii=False),
                    encoding="utf-8", newline="\n",
                )
                print(
                    f"[{done_calls}/{total_calls}] {case['id']} {arm} rep{rep}: "
                    f"code_lines={rec['code_block_lines']} repos={rec['cited_repos']} "
                    f"tokens={rec['prompt_tokens']}+{rec['completion_tokens']} {rec['latency_s']}s",
                    flush=True,
                )

    summary = build_summary(cases, runs)
    results = {
        "version": 1,
        "mode": "offline_mock_smoke_test" if args.mock else "real_ollama_generation",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "skill_version": "unknown",
        "config": {
            "model": args.model if not args.mock else "MOCK-NOT-A-REAL-MODEL",
            "repeats": args.repeats,
            "temperature": args.temperature,
            "num_predict": args.num_predict,
            "num_ctx": args.num_ctx,
            "seed_base": args.seed_base,
            "oss_count": sum(1 for c in cases if c["category"] == "oss_available"),
            "custom_count": sum(1 for c in cases if c["category"] != "oss_available"),
            "ollama_url": args.ollama_url if not args.mock else "offline-mock",
        },
        "cases": cases,
        "repo_verification": repo_lookup,
        "summary": summary,
        "runs": runs,
    }
    sk_ver = re.search(r"(?m)^version:\s*([^\s#]+)", skill_text)
    results["skill_version"] = sk_ver.group(1) if sk_ver else "unknown"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    if not args.mock:
        report_path = out_path.with_name("ab_report.md")
        report_path.write_text(normalize_lf(render_markdown_report(results)), encoding="utf-8", newline="\n")
    partial_path.unlink(missing_ok=True)
    print(f"OK wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
