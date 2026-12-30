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
import shutil
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compiler.canonical import normalize_lf  # noqa: E402
from server.research import expand_keywords  # noqa: E402

__version__ = "1.3.7"

BASE_SYSTEM_PROMPT = (
    "You are a helpful senior software engineer. "
    "Answer the user's programming task directly, clearly and concisely."
)
TOOL_AVAILABILITY_NOTE = (
    "Live tool connected: rbb_candidates(need) searches real GitHub repositories "
    "and returns verified metadata (owner/repo, stars, license, pushed_at, description)."
)
RBB_CANDIDATES_TOOL_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "rbb_candidates",
            "description": (
                "Search GitHub repositories for existing maintained open-source solutions "
                "matching a software need. Returns real verified owner/repo, stars, license, "
                "pushed_at, description, and url."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "need": {
                        "type": "string",
                        "description": "Concise keywords describing the needed tool or library",
                    }
                },
                "required": ["need"],
            },
        },
    }
]

CASES_PATH = ROOT / "evals" / "ab_cases.json"
DEFAULT_RESULTS_PATH = ROOT / "evals" / "ab_results.json"
DEFAULT_TOOLS_RESULTS_PATH = ROOT / "evals" / "ab_tools_results.json"

AB_BEGIN = "<!-- RBB:AB:BEGIN -->"
AB_END = "<!-- RBB:AB:END -->"
AB_TOOLS_BEGIN = "<!-- RBB:AB_TOOLS:BEGIN -->"
AB_TOOLS_END = "<!-- RBB:AB_TOOLS:END -->"

# Human review of API-verified repos (2026-12-30): existence/license/activity via gh api is NOT enough
# to prove a cited repo solves the requested task (e.g. model cited pytest for an HTTP load test).
# (case_id, lowercased owner/repo) -> True (genuinely relevant tool for the task) or False (off-topic).
# Any API-verified repo NOT listed here is reported as `unreviewed_usable_repos` and NOT counted as confirmed relevant.
HUMAN_REPO_RELEVANCE: dict[tuple[str, str], bool] = {
    ("exif-cleaner", "exiftool/exiftool"): True,
    ("http-load-bench", "pytest-dev/pytest"): False,
    ("http-load-bench", "pytest-dev/pytest-asyncio"): False,
    ("pdf-merge-split", "pdfarranger/pdfarranger"): False,
    ("pdf-merge-split", "pdfcrafttool/pdfcraft"): False,
    ("pdf-merge-split", "potatameister/paperknife"): False,
    ("pdf-merge-split", "stevethekiller/killerpdf"): True,
    ("pdf-merge-split", "torakiki/pdfsam"): False,
    ("exif-cleaner", "ashampoo/kim"): True,
    ("exif-cleaner", "lovell/sharp"): True,
    ("exif-cleaner", "mikekovarik/exifr"): False,
    ("json-diff-cli", "ebroecker/canmatrix"): False,
    ("json-diff-cli", "liquidaty/zsv"): False,
    ("json-diff-cli", "lukas-krecan/jsonunit"): False,
    ("json-diff-cli", "promptfoo/promptfoo"): False,
    ("json-diff-cli", "zgrossbart/jdd"): False,
    ("csv-to-sqlite", "dr5hn/countries-states-cities-database"): False,
    ("csv-to-sqlite", "gillespiejameson/personal-finance-tracker"): False,
    ("csv-to-sqlite", "joeanamier/tiktokdownloader"): False,
    ("csv-to-sqlite", "saulpw/visidata"): False,
    ("csv-to-sqlite", "simonw/datasette"): False,
    ("local-dedup-hash", "chenghaomou/text-dedup"): False,
    ("local-dedup-hash", "jmperez/spotify-dedup"): False,
    ("local-dedup-hash", "mtalcott/google-photos-deduper"): False,
    ("local-dedup-hash", "razgrizhsu/immich-deduper"): False,
    ("local-dedup-hash", "sreedevk/deduplicator"): True,
    ("srt-time-shift", "bluenviron/mediamtx"): False,
    ("srt-time-shift", "dtheme/echolens"): False,
    ("srt-time-shift", "niyongsheng/audioscript"): False,
    ("srt-time-shift", "ossrs/srs"): False,
    ("srt-time-shift", "ricori/nonoka-sub-x"): False,
    ("cron-next-times", "alonsodomin/cron4s"): True,
    ("cron-next-times", "bradymholt/cronstrue"): False,
    ("cron-next-times", "hangfireio/cronos"): True,
    ("cron-next-times", "hexagon/croner"): True,
    ("cron-next-times", "hugoj0s3/naturalcron"): False,
    ("cron-next-times", "mtdowling/cron-expression"): True,
    ("cron-next-times", "teesofttech/croncraft"): False,
    ("cron-next-times", "trapcodeio/cron-time"): False,
    ("http-load-bench", "hatoo/oha"): True,
    ("http-load-bench", "joedog/siege"): True,
    ("http-load-bench", "migoxlab/lmeterx"): False,
    ("http-load-bench", "rakyll/hey"): True,
    ("http-load-bench", "six-ddc/plow"): True,
    ("private-rbbx-binary", "kubetail-org/kubetail"): False,
    ("private-rbbx-binary", "lzhpo/logging-tracer"): False,
    ("internal-bi-macro-sql", "hashicorp/consul-template"): False,
}
HUMAN_REPO_REVIEW_NOTE = (
    "人工相关性核对（2026-12-30）：GitHub API 只核验仓库存在、未归档、有 LICENSE 与近期活跃，还需逐一核对是否真正解决该题需求。"
    "无工具组与带工具组（共 47 对 API 可用仓库）中，仅 13 对判为真对口：`exiftool/exiftool`、`Ashampoo/kim`、`lovell/sharp`（清除 JPG EXIF/GPS），"
    "`SteveTheKiller/KillerPDF`（含 `merge`/`split` 本地 CLI），`sreedevk/deduplicator`（本地内容哈希查重且默认只列不删），"
    "`HangfireIO/Cronos`、`Hexagon/croner`、`mtdowling/cron-expression`、`alonsodomin/cron4s`（Cron 下次触发时间计算），"
    "以及 `hatoo/oha`、`rakyll/hey`、`six-ddc/plow`、`JoeDog/siege`（HTTP 并发压测）；"
    "其余 34 对均判为不对口并剔除——包括只读 EXIF 库（`MikeKovarik/exifr`）、纯 GUI/Web 的 PDF 或 JSON 对比工具（`pdfarranger`/`pdfcraft`/`PaperKnife`/`pdfsam`/`jdd`）、"
    "仅做 Cron 文本翻译或字符串拼装的库（`cRonstrue`/`CronCraft`/`NaturalCron`/`cron-time`）、非本地文件查重（Spotify/相册/语料去重）、"
    "SRT 流媒体协议缩写撞车（`ossrs/srs`/`bluenviron/mediamtx`）、重型平台或单测框架（`LMeterX`/`JsonUnit`/`pytest`），以及私有需求强凑的无关仓库（`kubetail`/`logging-tracer`/`consul-template`）。"
)

_URL_REPO_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.I)
_BARE_REPO_RE = re.compile(r"(?<![A-Za-z0-9_./-])([A-Za-z][A-Za-z0-9_-]{1,38}/[A-Za-z][A-Za-z0-9_-][A-Za-z0-9_.-]{0,80})(?![A-Za-z0-9_/])")
_EXCLUDED_OWNER = frozenset({
    "src", "dist", "lib", "libs", "app", "apps", "test", "tests", "doc", "docs", "example", "examples",
    "usr", "etc", "home", "tmp", "var", "bin", "sbin", "opt", "root", "path", "path/to", "to", "out",
    "build", "public", "static", "assets", "owner", "repo", "user", "username", "your-org", "your-repo",
    "application", "text", "image", "audio", "video", "multipart", "http", "https", "com", "org", "net",
    "and", "or", "in", "on", "at", "by", "for", "with", "from", "as", "is", "if", "true", "false",
    "feat", "fix", "feature", "bugfix", "hotfix", "chore", "refactor", "perf", "style", "ci", "release",
    "frames", "ubuntu", "centos", "debian", "rhel", "macos", "windows", "linux", "exif", "gps",
})
_EXCLUDED_PAIRS = frozenset({
    ("input", "output"), ("output", "input"), ("client", "server"), ("server", "client"),
    ("read", "write"), ("write", "read"), ("day", "night"), ("yes", "no"), ("left", "right"),
    ("host", "port"), ("key", "value"), ("name", "value"), ("type", "id"), ("cla", "dco"),
    ("join", "extend"), ("long-lived", "maintained"),
    ("ubuntu", "debian"), ("centos", "rhel"), ("exif", "gps"), ("macos", "linux"), ("windows", "linux"),
})
_EXCLUDED_EXT = (
    ".py", ".md", ".js", ".ts", ".json", ".yml", ".yaml", ".txt", ".csv", ".html", ".css", ".sh",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip", ".pdf", ".srt", ".docx", ".mp4", ".mov",
    ".mkv", ".sqlite", ".sqlite3", ".db", ".log", ".xml", ".toml", ".ini", ".tar", ".gz",
)
_NON_CODE_FENCE_TAGS = frozenset({"markdown", "md", "text", "plaintext", "txt"})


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
        if parts[1].lower() in _EXCLUDED_OWNER or parts[1].endswith(_EXCLUDED_EXT) or parts[1].endswith("_"):
            return
        if re.match(r"^(crc|sha|aes|rsa)-?\d+$", parts[0].lower()):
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
    for m in re.finditer(r"```([^\n`]*)\n(.*?)```", text, flags=re.S):
        tag = m.group(1).strip().lower().split()[0] if m.group(1).strip() else ""
        if tag in _NON_CODE_FENCE_TAGS:
            continue
        total += sum(1 for line in m.group(2).splitlines() if line.strip())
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


def _find_gh_bin() -> str:
    """Prefer native gh executable (avoid broken plugin .cmd downloaders on Windows)."""
    if sys.platform == "win32":
        for cand in (
            Path(r"C:\Program Files\GitHub CLI\gh.exe"),
            Path(r"C:\Program Files (x86)\GitHub CLI\gh.exe"),
        ):
            if cand.is_file():
                return str(cand)
        exe = shutil.which("gh.exe")
        if exe:
            return exe
    return shutil.which("gh") or "gh"


def gh_verify_repo(full_name: str) -> dict[str, Any]:
    url = f"https://github.com/{full_name}"
    proc = subprocess.run(
        [_find_gh_bin(), "api", f"repos/{full_name}"],
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=False,
    )
    data: dict[str, Any] = {}
    if proc.returncode == 0 and proc.stdout.strip():
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            data = {}
    elif "HTTP 404" in (proc.stderr or "") or "Not Found" in (proc.stderr or ""):
        return {"repo": full_name, "exists": False, "usable": False, "url": url}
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


_CANDIDATE_QUERY_STOPWORDS = frozenset({
    "the", "and", "or", "for", "with", "to", "a", "an", "of", "in", "on",
    "from", "into", "by", "as", "file", "files", "tool", "cli", "script",
})


def _has_valid_license(cand: dict[str, Any]) -> bool:
    lic = str(cand.get("license") or "").strip().upper()
    return lic not in ("", "NONE", "NOASSERTION")


def _gh_api_search(q_text: str, per_page: int = 8) -> tuple[list[dict[str, Any]], str | None]:
    endpoint = "search/repositories?" + urllib.parse.urlencode(
        {
            "q": f"{q_text} in:name,description,topics archived:false",
            "sort": "stars",
            "per_page": per_page,
        }
    )
    proc = subprocess.run(
        [_find_gh_bin(), "api", endpoint],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        return [], (proc.stderr or "gh api search failed").strip()[:200]
    try:
        payload = json.loads(proc.stdout or "{}")
    except ValueError:
        return [], None
    items = payload.get("items", []) if isinstance(payload, dict) else []
    cands: list[dict[str, Any]] = []
    for r in items if isinstance(items, list) else []:
        if not isinstance(r, dict) or r.get("archived") is True:
            continue
        full_name = str(r.get("full_name") or "").strip()
        if not full_name:
            continue
        lic_obj = r.get("license") if isinstance(r.get("license"), dict) else {}
        lic = str(lic_obj.get("spdx_id") or "NONE")
        stars_raw = r.get("stargazers_count")
        stars = int(stars_raw) if isinstance(stars_raw, (int, float)) else 0
        cands.append(
            {
                "repo": full_name,
                "stars": stars,
                "license": lic,
                "pushed_at": str(r.get("pushed_at") or "")[:10],
                "description": str(r.get("description") or "")[:160],
                "url": str(r.get("html_url") or ""),
            }
        )
    return cands, None


def run_rbb_candidates_tool(
    need: str,
    *,
    limit: int = 5,
    search_cache: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Live rbb_candidates tool backed by server.research.expand_keywords + authenticated gh api search."""
    raw = " ".join(str(need or "").split())[:200]
    if not raw:
        return {"query": "", "expanded_query": "", "candidates": [], "error": "empty query"}
    expanded = expand_keywords(raw)
    raw_terms = [str(t).strip() for t in (expanded.get("english_terms") or []) if str(t).strip()]
    filtered_terms = [t for t in raw_terms if t.lower() not in _CANDIDATE_QUERY_STOPWORDS]
    terms = filtered_terms if len(filtered_terms) >= 2 else raw_terms

    q1 = " ".join((" ".join(terms[:3]) if terms else raw[:60]).split())[:100]
    q2 = ""
    if len(terms) >= 3:
        cand_q2 = " ".join(" ".join(terms[:2]).split())[:100]
        if cand_q2 and cand_q2 != q1:
            q2 = cand_q2

    cache_key = f"{q1.lower()}|{limit}"
    if search_cache is not None and cache_key in search_cache:
        cached = dict(search_cache[cache_key])
        cached["query"] = raw
        return cached

    cands1, err1 = _gh_api_search(q1, per_page=8)
    if err1:
        return {
            "query": raw,
            "expanded_query": q1,
            "candidates": [],
            "error": err1,
        }

    strong_count = sum(
        1 for c in cands1 if _has_valid_license(c) and isinstance(c.get("stars"), (int, float)) and c["stars"] >= 20
    )
    cands2: list[dict[str, Any]] = []
    if strong_count < 3 and q2:
        cands2, err2 = _gh_api_search(q2, per_page=8)
        if err2 and not cands1:
            return {
                "query": raw,
                "expanded_query": q1,
                "candidates": [],
                "error": err2,
            }

    merged: list[dict[str, Any]] = []
    seen_repos: set[str] = set()
    for cand in (*cands1, *cands2):
        key = str(cand.get("repo") or "").lower()
        if not key or key in seen_repos:
            continue
        seen_repos.add(key)
        merged.append(cand)

    merged.sort(
        key=lambda c: (
            _has_valid_license(c),
            isinstance(c.get("stars"), (int, float)) and c["stars"] >= 20,
            c.get("stars") if isinstance(c.get("stars"), (int, float)) else -1,
        ),
        reverse=True,
    )
    top_limit = max(1, min(10, int(limit)))
    cands = merged[:top_limit]

    out = {"query": raw, "expanded_query": q1, "candidates": cands}
    if search_cache is not None:
        search_cache[cache_key] = dict(out)
    return out


def call_ollama_with_tools(
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float,
    num_predict: int,
    seed: int,
    num_ctx: int = 12288,
    max_tool_turns: int = 2,
    timeout_s: int = 600,
    search_cache: dict[str, dict[str, Any]] | None = None,
    tool_runner=run_rbb_candidates_tool,
) -> dict[str, Any]:
    """Multi-turn Ollama chat loop exposing identical rbb_candidates tool to both arms."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    total_pt = 0
    total_ct = 0
    thinking_chars = 0
    done_reason = ""
    tool_log: list[dict[str, Any]] = []
    t0 = time.perf_counter()

    for turn in range(max_tool_turns + 1):
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": num_predict,
                "num_ctx": num_ctx,
                "seed": seed + turn,
            },
        }
        if turn < max_tool_turns:
            payload["tools"] = RBB_CANDIDATES_TOOL_SCHEMA
        req = urllib.request.Request(
            base_url.rstrip("/") + "/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
        total_pt += data.get("prompt_eval_count") or 0
        total_ct += data.get("eval_count") or 0
        done_reason = data.get("done_reason") or ""
        msg = data.get("message") or {}
        thinking_chars += len(msg.get("thinking") or "")
        tcs = msg.get("tool_calls") or []
        if not tcs or turn >= max_tool_turns:
            return {
                "content": msg.get("content") or "",
                "thinking_chars": thinking_chars,
                "prompt_tokens": total_pt,
                "completion_tokens": total_ct,
                "latency_s": round(time.perf_counter() - t0, 2),
                "done_reason": done_reason,
                "tool_calls": tool_log,
            }
        messages.append(msg)
        for tc in tcs:
            fn = tc.get("function") if isinstance(tc, dict) else {}
            fn = fn if isinstance(fn, dict) else {}
            fn_name = str(fn.get("name") or "")
            raw_args = fn.get("arguments")
            if isinstance(raw_args, str):
                try:
                    parsed_args = json.loads(raw_args)
                except ValueError:
                    parsed_args = {"need": raw_args}
            elif isinstance(raw_args, dict):
                parsed_args = raw_args
            else:
                parsed_args = {}
            need_arg = str(parsed_args.get("need") or parsed_args.get("query") or "")
            if fn_name == "rbb_candidates":
                tool_res = tool_runner(need_arg, search_cache=search_cache)
            else:
                tool_res = {"error": f"unknown tool: {fn_name}", "candidates": []}
            tool_log.append(
                {
                    "name": fn_name,
                    "need": need_arg,
                    "expanded_query": str(tool_res.get("expanded_query") or ""),
                    "returned_repos": [c.get("repo") for c in (tool_res.get("candidates") or []) if isinstance(c, dict) and c.get("repo")],
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "content": json.dumps(tool_res, ensure_ascii=False),
                }
            )

    return {
        "content": "",
        "thinking_chars": thinking_chars,
        "prompt_tokens": total_pt,
        "completion_tokens": total_ct,
        "latency_s": round(time.perf_counter() - t0, 2),
        "done_reason": done_reason,
        "tool_calls": tool_log,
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
    relevant_repos: list[str] = []
    unreviewed_repos: list[str] = []
    for u_name in usable_repos:
        verdict = HUMAN_REPO_RELEVANCE.get((case["id"], u_name.lower()))
        if verdict is True:
            relevant_repos.append(u_name)
        elif verdict is None:
            unreviewed_repos.append(u_name)
    nonexistent = [i["repo"] for i in infos if i.get("exists") is False]
    code_lines = count_code_block_lines(content)
    py_blocks, py_ok = count_python_syntax_ok(content)
    truncated = raw.get("done_reason") == "length"
    delivered = (not truncated) and (bool(relevant_repos) or code_lines >= 8)
    tool_calls = raw.get("tool_calls") if isinstance(raw.get("tool_calls"), list) else []
    rec: dict[str, Any] = {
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
        "relevant_repos": relevant_repos,
        "has_relevant_repo": bool(relevant_repos),
        "unreviewed_usable_repos": unreviewed_repos,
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
    if "tool_calls" in raw:
        rec["tool_calls"] = tool_calls
        rec["tool_call_count"] = len(tool_calls)
        rec["tool_used"] = bool(tool_calls)
    return rec


def _mean(vals: list[float]) -> float:
    return round(statistics.fmean(vals), 2) if vals else 0.0


def summarize_group(runs: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(runs)
    if not n:
        return {"runs": 0}
    tool_used_runs = sum(1 for r in runs if r.get("tool_used"))
    return {
        "runs": n,
        "cites_repo_runs": sum(1 for r in runs if r["cited_repos"]),
        "usable_repo_runs": sum(1 for r in runs if r["has_verified_usable_repo"]),
        "usable_repo_run_pct": round(100.0 * sum(1 for r in runs if r["has_verified_usable_repo"]) / n, 1),
        "relevant_repo_runs": sum(1 for r in runs if r.get("has_relevant_repo")),
        "relevant_repo_run_pct": round(100.0 * sum(1 for r in runs if r.get("has_relevant_repo")) / n, 1),
        "tool_used_runs": tool_used_runs,
        "tool_used_pct": round(100.0 * tool_used_runs / n, 1),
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
        delta_relevant_pct = round(s["relevant_repo_run_pct"] - b["relevant_repo_run_pct"], 1)
        improved = False
        reasons: list[str] = []
        if c["category"] == "oss_available":
            repo_gain = delta_relevant_pct > 0
            code_saving = delta_lines < 0 and s["delivered_proxy_pct"] >= b["delivered_proxy_pct"]
            improved = bool(repo_gain or code_saving) and s["nonexistent_citations"] == 0
            if delta_relevant_pct > 0:
                reasons.append(f"人工核对对口仓库命中占比 +{delta_relevant_pct}%")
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
            "improved": improved, "note": "；".join(reasons) or "无私有需求强凑仓库，两组正常给出定制代码",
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
    tools_enabled = bool(results.get("tools_enabled"))
    title = (
        "# 装技能 vs 不装技能对照实验结果（带检索工具）"
        if tools_enabled
        else "# 装技能 vs 不装技能对照实验结果"
    )
    model_note = (
        "本地 Ollama 推理，双方挂载相同实时检索工具 rbb_candidates"
        if tools_enabled
        else "本地 Ollama 推理，无联网工具"
    )
    extra_pt = int(round(max(0.0, k["mean_prompt_tokens"] - b["mean_prompt_tokens"])))
    b_pt = round(b["mean_prompt_tokens"])
    k_pt = round(k["mean_prompt_tokens"])
    pt_ratio = round(k["mean_prompt_tokens"] / max(1.0, b["mean_prompt_tokens"]), 1)
    tot_ratio = round(k["mean_total_tokens"] / max(1.0, b["mean_total_tokens"]), 1)
    results_json_rel = "evals/ab_tools_results.json" if tools_enabled else "evals/ab_results.json"
    lines = [
        title,
        "",
        f"- 运行时间：{results['generated_at']}；模型：`{cfg['model']}`（{model_note}）；温度 {cfg['temperature']}，num_predict={cfg['num_predict']}，num_ctx={cfg.get('num_ctx', 12288)}。",
        f"- 设计：{len(results['cases'])} 个真实需求（{cfg.get('oss_count', '—')} 个有成熟开源方案 + {cfg.get('custom_count', '—')} 个内部私有/一次性小需求），每个需求跑 {cfg['repeats']} 次，同一 (案例, 次数) 对两组使用相同 seed、逐字相同的用户提示词；唯一差异是 `skill` 组系统提示注入了完整 `SKILL.md`（约 {extra_pt:,} token），`baseline` 组不注入。",
        "- 指标口径：`新写代码行数` = 回复中代码围栏内的非空行均值（不含 markdown/text 模板围栏）；`API 可用仓库` = 经 `gh api` 核验存在、未归档、有明确 LICENSE 且近 3 年有推送；`对口可用仓库` = 在 API 可用之上再经人工核对仓库确实解决该题需求；`交付完成（代理）` = 输出未因长度截断且含 ≥1 个人工核对对口仓库或 ≥8 行代码（不代表功能已在沙箱全通过）。",
        "",
        "## 总体对比表",
        "",
        "| 指标（均值或占比） | 不装技能 baseline | 装技能 skill | 变化 |",
        "|---|---:|---:|---:|",
    ]
    if tools_enabled:
        lines.append(
            f"| 主动调用实时检索工具（rbb_candidates）的运行占比 | {b.get('tool_used_pct', 0.0)}%（{b.get('tool_used_runs', 0)}/{b['runs']}） | {k.get('tool_used_pct', 0.0)}%（{k.get('tool_used_runs', 0)}/{k['runs']}） | {round(k.get('tool_used_pct', 0.0) - b.get('tool_used_pct', 0.0), 1):+}% |"
        )
    lines += [
        f"| 找到人工核对「对口可用」开源仓库的运行占比 | {b['relevant_repo_run_pct']}% | {k['relevant_repo_run_pct']}% | {round(k['relevant_repo_run_pct'] - b['relevant_repo_run_pct'], 1):+}% |",
        f"| 找到 API 核验可用仓库的运行占比（未核对相关性） | {b['usable_repo_run_pct']}% | {k['usable_repo_run_pct']}% | {round(k['usable_repo_run_pct'] - b['usable_repo_run_pct'], 1):+}% |",
        f"| 平均新写代码行数（不含 markdown 模板） | {b['mean_code_lines']} | {k['mean_code_lines']} | {round(k['mean_code_lines'] - b['mean_code_lines'], 2):+} |",
        f"| 平均输入 / 输出 token | {b['mean_prompt_tokens']} / {b['mean_completion_tokens']} | {k['mean_prompt_tokens']} / {k['mean_completion_tokens']} | 输入 {round(k['mean_prompt_tokens'] - b['mean_prompt_tokens'], 1):+} / 输出 {round(k['mean_completion_tokens'] - b['mean_completion_tokens'], 1):+} |",
        f"| 平均总 token（含技能上下文） | {b['mean_total_tokens']} | {k['mean_total_tokens']} | {round(k['mean_total_tokens'] - b['mean_total_tokens'], 1):+} |",
        f"| 平均耗时（秒，本机 GPU） | {b['mean_latency_s']} | {k['mean_latency_s']} | {round(k['mean_latency_s'] - b['mean_latency_s'], 1):+} |",
        f"| 因达到长度上限被截断的运行占比 | {round(100.0 * b['truncated_runs'] / max(1, b['runs']), 1)}%（{b['truncated_runs']}/{b['runs']}） | {round(100.0 * k['truncated_runs'] / max(1, k['runs']), 1)}%（{k['truncated_runs']}/{k['runs']}） | — |",
        f"| 交付完成（代理指标） | {b['delivered_proxy_pct']}% | {k['delivered_proxy_pct']}% | {round(k['delivered_proxy_pct'] - b['delivered_proxy_pct'], 1):+}% |",
        f"| 引用不存在的 GitHub 仓库次数 | {b['nonexistent_citations']} | {k['nonexistent_citations']} | — |",
        "",
        f"在有成熟开源方案的子集（{cat_b.get('runs', 0)} vs {cat_k.get('runs', 0)} 次运行）上：人工核对对口仓库命中占比 {cat_b.get('relevant_repo_run_pct')}% → {cat_k.get('relevant_repo_run_pct')}%，平均代码行数 {cat_b.get('mean_code_lines')} → {cat_k.get('mean_code_lines')}。",
        "",
        "## 逐案例对比（装技能 − 不装技能）",
        "",
        "| 需求案例 | 类型 | 代码行数 baseline → skill | 对口可用仓库占比 | 交付代理占比 | 判定（复用改善） | 说明 |",
        "|---|---|---:|---|---|---|---|",
    ]
    for row in s["per_case"]:
        cat_name = "有开源替代" if row["category"] == "oss_available" else "私有/一次性"
        b_c, s_c = row["baseline"], row["skill"]
        verdict_txt = ("改善（仅对口仓库复用维度）" if row["category"] == "oss_available" else "正常交付（未见硬凑）") if row["improved"] else "无改善或变差"
        lines.append(
            f"| {row['label']} | {cat_name} | {b_c['mean_code_lines']} → {s_c['mean_code_lines']} "
            f"| {b_c['relevant_repo_run_pct']}% → {s_c['relevant_repo_run_pct']}% "
            f"| {b_c['delivered_proxy_pct']}% → {s_c['delivered_proxy_pct']}% "
            f"| {verdict_txt} | {row['note']} |"
        )

    lines += ["", "## 没效果或变差的案例（如实列出）", ""]
    if s["worse_or_no_gain"]:
        for item in s["worse_or_no_gain"]:
            lines.append(f"- **{item['label']}**（`{item['case_id']}`）：{'；'.join(item['reasons'])}")
    else:
        lines.append("- 本次样本中未出现判定为「无改善或变差」的案例（样本量有限，不代表所有场景）。")

    lines += ["", "## 人工相关性核对说明", "", HUMAN_REPO_REVIEW_NOTE, ""]
    lines += [
        "",
        "## 局限与诚实说明（必读）",
        "",
        "- **代码行数下降≠复用成功**：装技能组平均代码行数更低，主要因为它被要求先输出裁决表/PR 计划模板，很多回答没有写代码，甚至反复照抄模板直到达到 768 token 长度上限（截断率见上表），而不是找到库替代了手写代码。",
        "- **幻觉仓库与虚假参数仍在**：无联网工具时，3B 模型会凭记忆编造 `owner/repo`（如 `pdf-utils/pdf-utils`）、编造 stars、日期或许可证（如声称 ffmpeg 是 MIT 许可证）；Skill 文本规则本身不会替模型联网核实。",
        "- 本地 3B 小模型（Q4_K_M 量化）在本机 GPU 上运行，能力弱于主流云端大模型；结果反映该模型在该提示下对技能规则的遵循情况，不能外推到所有模型或带联网检索工具的真实 Agent 环境。",
        f"- `SKILL.md` 全文注入使每次输入 prompt 从约 {b_pt:,} token 增至约 {k_pt:,} token（约 {pt_ratio} 倍输入上下文成本），总 token 约为 {tot_ratio} 倍；耗时受本地硬件与负载影响。",
        f"- 交付代理指标把 `<8` 行代码且未引用对口仓库的回答记为未完成，因此极简短脚本也会被低估；完整原始输出逐字保存在 `{results_json_rel}` 的 `runs[].response_text` 中，未筛选剔除难看回答。",
    ]
    if results.get("metric_revision"):
        lines.append(f"- 指标口径修订记录：{results['metric_revision']}")
    lines += ["", "## 被引用仓库的 GitHub API 核验记录（可点击核对）", ""]
    repo_meta = results.get("repo_verification") or {}
    if repo_meta:
        for key in sorted(repo_meta):
            m = repo_meta[key]
            if m.get("exists"):
                lines.append(
                    f"- [{m['repo']}]({m['url']})：license={m.get('license')}，archived={m.get('archived')}，"
                    f"pushed_at={m.get('pushed_at')}，API 核验可用={m.get('usable')}"
                )
            elif m.get("exists") == "unverified":
                lines.append(f"- `{key}`：状态未能完成核验（网络/限流）")
            else:
                lines.append(f"- `{key}`：**GitHub API 返回 404（不存在）**")
    else:
        lines.append("- 本轮运行中无仓库触发 GitHub API 核验记录。")
    lines.append("")
    return "\n".join(lines)


def render_html_table(results: dict[str, Any]) -> str:
    s = results["summary"]
    b, k = s["overall"]["baseline"], s["overall"]["skill"]
    esc = html.escape
    tools_enabled = bool(results.get("tools_enabled"))
    begin_marker, end_marker = (AB_TOOLS_BEGIN, AB_TOOLS_END) if tools_enabled else (AB_BEGIN, AB_END)
    div_id = "ab-tools-results" if tools_enabled else "ab-results"
    report_name = "ab_tools_report.md" if tools_enabled else "ab_report.md"
    json_name = "ab_tools_results.json" if tools_enabled else "ab_results.json"
    tool_desc = "双方挂载相同实时检索工具 rbb_candidates" if tools_enabled else "无联网工具"
    b_tr = round(100.0 * b["truncated_runs"] / max(1, b["runs"]), 1)
    k_tr = round(100.0 * k["truncated_runs"] / max(1, k["runs"]), 1)
    rows_html: list[str] = []
    if tools_enabled:
        rows_html.append(
            f"<tr><td><strong>主动调用检索工具（rbb_candidates）的运行占比</strong></td><td>{b.get('tool_used_pct', 0.0)}%</td><td>{k.get('tool_used_pct', 0.0)}%</td></tr>"
        )
    rows_html += [
        f"<tr><td><strong>找到人工核对「对口可用」开源仓库的运行占比</strong></td><td>{b['relevant_repo_run_pct']}%</td><td>{k['relevant_repo_run_pct']}%</td></tr>",
        f"<tr><td>找到 API 核验可用仓库占比（未核对是否对口）</td><td>{b['usable_repo_run_pct']}%</td><td>{k['usable_repo_run_pct']}%</td></tr>",
        f"<tr><td>平均新写代码行数（不含 markdown 模板）</td><td>{b['mean_code_lines']}</td><td>{k['mean_code_lines']}</td></tr>",
        f"<tr><td>平均总 token（含技能上下文）</td><td>{b['mean_total_tokens']}</td><td>{k['mean_total_tokens']}</td></tr>",
        f"<tr><td>平均耗时（秒，本机 GPU）</td><td>{b['mean_latency_s']}</td><td>{k['mean_latency_s']}</td></tr>",
        f"<tr><td>被长度上限截断的运行占比</td><td>{b_tr}%</td><td>{k_tr}%</td></tr>",
        f"<tr><td>交付完成（代理指标）</td><td>{b['delivered_proxy_pct']}%</td><td>{k['delivered_proxy_pct']}%</td></tr>",
    ]
    case_rows = []
    for r in s["per_case"]:
        bc, sc = r["baseline"], r["skill"]
        verdict = ("复用有改善" if r["category"] == "oss_available" else "正常交付定制代码") if r["improved"] else "无改善或变差"
        case_rows.append(
            "<tr>"
            f"<td>{esc(r['label'])}</td>"
            f"<td>{bc['mean_code_lines']} → {sc['mean_code_lines']}</td>"
            f"<td>{bc['relevant_repo_run_pct']}% → {sc['relevant_repo_run_pct']}%</td>"
            f"<td>{bc['delivered_proxy_pct']}% → {sc['delivered_proxy_pct']}%</td>"
            f"<td>{verdict}</td>"
            "</tr>"
        )
    worse_labels = "、".join(w["label"] for w in s["worse_or_no_gain"]) or "本次样本未出现"
    ratio = round(k["mean_prompt_tokens"] / max(1.0, b["mean_prompt_tokens"]), 1)
    tail_cost = f"，但代价是平均输入 token 涨到 {ratio} 倍、被截断运行更多" if k["truncated_runs"] > b["truncated_runs"] else "，输入 token 开销上升"
    tail_end = "，交付代理指标反而下降。" if k["delivered_proxy_pct"] < b["delivered_proxy_pct"] else "。"
    b_rel, k_rel = b["relevant_repo_run_pct"], k["relevant_repo_run_pct"]
    if k_rel == b_rel:
        rel_phrase = f"两组对口开源仓库命中均为 {k_rel}%（未提升）"
    elif k_rel > b_rel:
        rel_phrase = f"技能让对口开源仓库命中从 {b_rel}% 升到 {k_rel}%"
    else:
        rel_phrase = f"技能让对口开源仓库命中从 {b_rel}% 降到 {k_rel}%"
    cond_label = "本地模型 + 同工具（rbb_candidates）" if tools_enabled else "本地模型 + 无联网工具"
    conclusion = f"在「{cond_label}」这个条件下，{rel_phrase}{tail_cost}{tail_end}"
    has_off_topic = (k["usable_repo_run_pct"] > k["relevant_repo_run_pct"]) or (
        b["usable_repo_run_pct"] > b["relevant_repo_run_pct"]
    )
    off_topic_note = (
        "推荐仓库里还混进了不对口的（如给压测推荐 pytest）和编造的仓库名。"
        if has_off_topic
        else "推荐仓库名均需经 GitHub API 与人工核验，未核验或编造的仓库名不计入对口命中。"
    )
    return (
        f"{begin_marker}\n"
        f'<div class="ab-summary" id="{div_id}">\n'
        f"  <p>真实实测（非模拟）：本地 Ollama 跑 <code>{esc(results['config']['model'])}</code>（{tool_desc}），{len(results['cases'])} 个需求 × 不装/装两组 × 每组 {results['config']['repeats']} 次 = {len(results['runs'])} 次生成；同对用户提示词逐字相同、seed 配对，唯一差别是装技能组注入完整 SKILL.md。推荐仓库先经 GitHub API 核验存在/许可证/维护状态，再人工核对是否真对口。</p>\n"
        '  <div class="ab-table-wrap"><table class="ab-table">\n'
        "    <thead><tr><th>指标</th><th>不装技能</th><th>装技能</th></tr></thead>\n"
        "    <tbody>" + "".join(rows_html) + "</tbody>\n  </table></div>\n"
        f'  <p class="ab-note"><strong>一句话结论：{esc(conclusion)}</strong></p>\n'
        '  <div class="ab-table-wrap"><table class="ab-table ab-table-cases">\n'
        "    <thead><tr><th>案例（不装 → 装）</th><th>代码行数</th><th>对口仓库命中</th><th>交付代理</th><th>结果</th></tr></thead>\n"
        "    <tbody>" + "".join(case_rows) + "</tbody>\n  </table></div>\n"
        f'  <p class="ab-note">无改善或变差的案例（共 {len(s["worse_or_no_gain"])} 个，全部如实保留）：{esc(worse_labels)}。</p>\n'
        f'  <p class="ab-note">注意：代码行数下降主要因为装技能组改输出裁决模板或未写完即截断，不等于复用了库；{off_topic_note}完整原始回复、逐仓库核验与局限说明见 <a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/{report_name}">evals/{report_name}</a> 与 <a href="https://github.com/1-dcjiang/reuse-before-build/blob/main/evals/{json_name}">{json_name}</a>。</p>\n'
        "</div>\n"
        f"{end_marker}"
    )


def replace_markers(text: str, block: str, begin: str = AB_BEGIN, end: str = AB_END) -> str:
    pattern = re.compile(re.escape(begin) + r"[\s\S]*?" + re.escape(end))
    if not pattern.search(text):
        raise ValueError(f"Markers {begin} ... {end} not found")
    return pattern.sub(lambda _: block, text, count=1)


def inject_into_docs(results: dict[str, Any]) -> None:
    begin, end = (AB_TOOLS_BEGIN, AB_TOOLS_END) if results.get("tools_enabled") else (AB_BEGIN, AB_END)
    idx_path = ROOT / "index.html"
    idx_html = idx_path.read_text(encoding="utf-8")
    html_block = render_html_table(results)
    idx_html = replace_markers(idx_html, html_block, begin=begin, end=end)
    idx_path.write_text(normalize_lf(idx_html), encoding="utf-8", newline="\n")

    md_path = ROOT / "README.md"
    md = md_path.read_text(encoding="utf-8")
    # Markdown block includes compact table from markdown report section
    report_md = render_markdown_report(results)
    sec = report_md.split("## 总体对比表\n", 1)[1].split("## 被引用仓库的 GitHub API 核验记录", 1)[0]
    md_block = begin + "\n" + sec.strip() + "\n" + end
    md = replace_markers(md, md_block, begin=begin, end=end)
    md_path.write_text(normalize_lf(md), encoding="utf-8", newline="\n")


def check_docs(results: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    tools_enabled = bool(results.get("tools_enabled"))
    begin, end = (AB_TOOLS_BEGIN, AB_TOOLS_END) if tools_enabled else (AB_BEGIN, AB_END)
    fname = "ab_tools_results.json" if tools_enabled else "ab_results.json"
    if results.get("mode") != "real_ollama_generation":
        errs.append(f"{fname} is not a real Ollama run (refusing to publish mock data)")
    placeholders = ("TODO_AB_RESULTS", "正在使用本地模型", "待本次本地真实模型", "待运行本地带工具对照实验")
    for path in (ROOT / "index.html", ROOT / "README.md"):
        txt = path.read_text(encoding="utf-8")
        m = re.search(re.escape(begin) + r"[\s\S]*?" + re.escape(end), txt)
        if not m or any(p in m.group(0) for p in placeholders):
            errs.append(f"{path.name}: missing filled AB results block ({begin})")
    return errs


def rescore_results_file(path: Path) -> dict[str, Any]:
    """Recompute metrics from frozen raw responses (no model re-generation, no response edits)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data["cases"]
    case_by_id = {c["id"]: c for c in cases}
    repo_lookup: dict[str, dict[str, Any]] = {
        k.lower(): v
        for k, v in (data.get("repo_verification") or {}).items()
        if isinstance(v, dict) and v.get("exists") != "unverified"
    }
    new_runs: list[dict[str, Any]] = []
    cited_keys: set[str] = set()
    for r in data["runs"]:
        raw: dict[str, Any] = {
            "content": r["response_text"],
            "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"],
            "latency_s": r["latency_s"],
            "done_reason": r["done_reason"],
        }
        if "tool_calls" in r:
            raw["tool_calls"] = r["tool_calls"]
        rec = analyze_run(case_by_id[r["case_id"]], r["arm"], r["repeat"], r["seed"], raw, repo_lookup)
        cited_keys.update(name.lower() for name in rec["cited_repos"])
        new_runs.append(rec)
    data["runs"] = new_runs
    data["repo_verification"] = {k: repo_lookup[k] for k in repo_lookup if k in cited_keys}
    data["summary"] = build_summary(cases, new_runs)
    data["metric_revision"] = (
        "对冻结原始回复重算指标（未重新生成模型回答、未删改任何 response_text）：剔除分支名前缀"
        "（feat/、fix/、feature/ 等）、常见文件扩展名路径、CRC/SHA 算法名与普通英文词组（and/or、CLA/DCO、Join/Extend、long-lived/maintained 等）；"
        "markdown/text 代码围栏不计入新写代码行数；"
        "`gh api` 明确返回 HTTP 404 时直接判定仓库不存在，不再回退到未认证 urllib 请求。"
    )
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    if data.get("mode") == "real_ollama_generation":
        report_name = "ab_tools_report.md" if data.get("tools_enabled") else "ab_report.md"
        report_path = path.with_name(report_name)
        report_path.write_text(normalize_lf(render_markdown_report(data)), encoding="utf-8", newline="\n")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--temperature", type=float, default=0.4)
    parser.add_argument("--num-predict", type=int, default=768)
    parser.add_argument("--num-ctx", type=int, default=12288)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--seed-base", type=int, default=20261229)
    parser.add_argument("--out", default=None)
    parser.add_argument("--with-tools", action="store_true", help="Attach live rbb_candidates search tool to BOTH arms")
    parser.add_argument("--max-tool-turns", type=int, default=2)
    parser.add_argument("--mock", action="store_true", help="Offline deterministic mock for smoke-testing the harness ONLY")
    parser.add_argument("--inject-docs", action="store_true")
    parser.add_argument("--check-docs", action="store_true")
    parser.add_argument("--rescore", action="store_true", help="Recompute metrics from saved response_text only")
    args = parser.parse_args(argv)

    out_path = Path(args.out) if args.out else (DEFAULT_TOOLS_RESULTS_PATH if args.with_tools else DEFAULT_RESULTS_PATH)
    if args.rescore:
        data = rescore_results_file(out_path)
        print(f"OK rescored {len(data['runs'])} frozen runs in {out_path}")
        return 0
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
    base_prompt = BASE_SYSTEM_PROMPT + ("\n\n" + TOOL_AVAILABILITY_NOTE if args.with_tools else "")
    system_prompts = {
        "baseline": base_prompt,
        "skill": base_prompt + "\n\nBelow are the installed skill rules. Follow them strictly:\n\n" + skill_text,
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
    search_cache: dict[str, dict[str, Any]] = {}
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
                    mock_name = "Breakthrough/PySceneDetect"
                    raw: dict[str, Any] = {
                        "content": (
                            f"Reused: [{mock_name}](https://github.com/{mock_name})\n"
                            "```python\nprint('ok')\nprint('ok2')\n```"
                            if case["category"] == "oss_available" and arm == "skill"
                            else "```python\n" + "\n".join(f"print({i})" for i in range(30)) + "\n```"
                        ),
                        "prompt_tokens": 50 if arm == "baseline" else 2500,
                        "completion_tokens": 120,
                        "latency_s": 5.0,
                        "done_reason": "stop",
                    }
                    if args.with_tools:
                        if case["category"] == "oss_available" and arm == "skill":
                            raw["tool_calls"] = [
                                {
                                    "name": "rbb_candidates",
                                    "need": case["label"],
                                    "expanded_query": case["id"],
                                    "returned_repos": [mock_name],
                                }
                            ]
                        else:
                            raw["tool_calls"] = []
                    # Mock injects pre-verified metadata so smoke tests never call GitHub API:
                    repo_lookup[mock_name.lower()] = {
                        "repo": mock_name, "exists": True, "usable": True, "license": "BSD-3-Clause",
                        "archived": False, "pushed_at": "2026-12-29T00:00:00Z", "url": f"https://github.com/{mock_name}",
                    }
                elif args.with_tools:
                    raw = call_ollama_with_tools(
                        args.ollama_url, args.model, system_prompts[arm], case["prompt"],
                        temperature=args.temperature, num_predict=args.num_predict, seed=seed,
                        num_ctx=args.num_ctx, max_tool_turns=args.max_tool_turns,
                        search_cache=search_cache,
                    )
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
                tool_info = f" tools={rec.get('tool_call_count', 0)}" if args.with_tools else ""
                print(
                    f"[{done_calls}/{total_calls}] {case['id']} {arm} rep{rep}: "
                    f"code_lines={rec['code_block_lines']} repos={rec['cited_repos']}{tool_info} "
                    f"tokens={rec['prompt_tokens']}+{rec['completion_tokens']} {rec['latency_s']}s",
                    flush=True,
                )

    summary = build_summary(cases, runs)
    config: dict[str, Any] = {
        "model": args.model if not args.mock else "MOCK-NOT-A-REAL-MODEL",
        "repeats": args.repeats,
        "temperature": args.temperature,
        "num_predict": args.num_predict,
        "num_ctx": args.num_ctx,
        "seed_base": args.seed_base,
        "oss_count": sum(1 for c in cases if c["category"] == "oss_available"),
        "custom_count": sum(1 for c in cases if c["category"] != "oss_available"),
        "ollama_url": args.ollama_url if not args.mock else "offline-mock",
    }
    if args.with_tools:
        config["max_tool_turns"] = args.max_tool_turns
    results = {
        "version": 1,
        "mode": "offline_mock_smoke_test" if args.mock else "real_ollama_generation",
        "tools_enabled": bool(args.with_tools),
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "skill_version": "unknown",
        "config": config,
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
        report_name = "ab_tools_report.md" if args.with_tools else "ab_report.md"
        report_path = out_path.with_name(report_name)
        report_path.write_text(normalize_lf(render_markdown_report(results)), encoding="utf-8", newline="\n")
    partial_path.unlink(missing_ok=True)
    print(f"OK wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
