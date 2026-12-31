"""Three-round structured research engine implementing references/discovery-playbook.md.

Rounds:
  0. Keyword expansion: 4 categories (function, domain, mechanism, alternative) + ZH->EN hints
  1. Direct GitHub: qualified repository search + awesome-list lookup
  2. Ecosystem: npm + crates.io + PyPI lookups
  3. People / issue archaeology: GitHub issue search + Hacker News (hn.algolia.com)

Offline / rate-limited runs NEVER invent repos; they return a structured manual search
checklist and mark unavailable sources explicitly.
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from server.cache import DiskCache
from server.providers.github import _sanitize_lang, _sanitize_query, search_issues, search_repositories
from server.providers.packages import lookup_pypi, search_crates, search_npm
from server.scoring import score_candidate

USER_AGENT = "join-before-build-evidence/1.3.9"
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]+")

ZH_EN_HINTS: dict[str, list[str]] = {
    "视频": ["video", "ffmpeg", "clip"],
    "短视频": ["shorts", "reels", "highlight"],
    "剪辑": ["clip", "editor", "cut"],
    "同步": ["sync", "mirror", "backup"],
    "笔记": ["notes", "obsidian", "markdown"],
    "插件": ["plugin", "extension", "addon"],
    "爬虫": ["crawler", "scraper", "spider"],
    "代理": ["proxy", "tunnel", "gateway"],
    "监控": ["monitor", "metrics", "observability"],
    "搜索": ["search", "index", "rag"],
    "翻译": ["translate", "i18n", "localization"],
    "压缩": ["compress", "archive", "optimizer"],
    "自动化": ["automation", "workflow", "scheduler"],
    "番茄钟": ["pomodoro", "timer"],
    "喝水": ["water", "reminder"],
    "提醒": ["reminder", "notification"],
    "周报": ["weekly", "report"],
    "日报": ["daily", "report"],
    "记账": ["budget", "finance", "expense"],
    "待办": ["todo", "task"],
    "日程": ["calendar", "schedule"],
    "表格": ["table", "spreadsheet"],
    "图表": ["chart", "dashboard"],
    "表单": ["form", "builder"],
    "审计": ["audit", "review"],
    "安全": ["security", "scanner"],
    "许可": ["license", "spdx"],
    "工作流": ["workflow", "pipeline"],
    "倒计时": ["countdown", "timer"],
    "聊天": ["chat", "bot"],
    "切片": ["scene", "split"],
    "切分": ["scene", "split"],
    "场景": ["scene", "detect"],
    "字幕": ["subtitle", "srt"],
    "去重": ["dedup", "duplicate"],
    "重复": ["duplicate", "dedup"],
    "压测": ["load", "benchmark", "http"],
    "并发": ["concurrent", "benchmark"],
    "照片": ["photo", "image"],
    "图片": ["image", "photo"],
    "清除": ["strip", "remove"],
    "清理": ["clean", "strip"],
    "合并": ["merge"],
    "拆分": ["split"],
    "对比": ["diff", "compare"],
    "差异": ["diff", "compare"],
    "导入": ["import", "loader"],
    "对齐": ["format", "align"],
    "格式化": ["format", "formatter"],
    "重命名": ["rename"],
    "改名": ["rename"],
    "定时": ["cron", "schedule"],
    "触发": ["cron", "schedule"],
    "工具": ["cli", "tool", "utility"],
    "服务": ["server", "service", "daemon"],
    "调度": ["scheduler", "cron", "queue"],
    "日志": ["logging", "log", "tracer"],
    "权限": ["auth", "rbac", "oauth"],
    "测试": ["testing", "benchmark", "linter"],
}

_CONNECTOR_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "or",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "to",
        "a",
        "an",
        "of",
        "in",
        "on",
        "is",
        "are",
        "be",
        "by",
        "as",
        "at",
    }
)

_EN_PROSE_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "to",
        "a",
        "an",
        "of",
        "in",
        "on",
        "is",
        "are",
        "be",
        "by",
        "as",
        "or",
        "my",
        "me",
        "make",
        "build",
        "create",
        "write",
        "want",
        "need",
        "help",
        "verify",
        "existing",
        "solutions",
        "run",
        "structured",
        "checks",
        "before",
        "generating",
        "new",
        "code",
        "interactive",
        "zero",
        "dependency",
        "opens",
        "directly",
        "minimal",
        "ready",
        "instant",
        "local",
        "installation",
        "automate",
        "multi",
        "step",
        "clear",
        "first",
        "second",
        "third",
        "open",
        "source",
        "opensource",
        "easy",
        "lightweight",
        "fast",
        "powerful",
        "friendly",
        "user",
        "based",
        "program",
        "application",
    }
)


_QUANTIFIER_TOKEN_RE = re.compile(
    # Suffix required: pure numbers (2048/360) and 4K/5G/2D stay as topic tokens; 30days is a duration.
    r"^\d+(?:\.\d+)?(?:b|kb|mb|gb|tb|pb|kib|mib|gib|tib|"
    r"ms|us|ns|s|sec|secs|min|mins|hr|hrs|day|days|"
    r"px|pt|dp|dpi|ppi|hz|khz|mhz|ghz|fps|bps|kbps|mbps|gbps|"
    r"p)\+?$",
    re.IGNORECASE,
)

_QUANTIFIER_UNIT_ALT = (
    r"b|byte|bytes|kb|mb|gb|tb|pb|kib|mib|gib|tib|"
    r"ms|us|ns|s|sec|secs|second|seconds|min|mins|minute|minutes|"
    r"hr|hrs|hour|hours|day|days|week|weeks|month|months|year|years|"
    r"px|pt|dp|dpi|ppi|hz|khz|mhz|ghz|fps|bps|kbps|mbps|gbps|"
    r"p"
)
_SPACED_QUANTIFIER_RE = re.compile(
    rf"(?<![A-Za-z0-9_.-])\d+(?:\.\d+)?\s+(?:{_QUANTIFIER_UNIT_ALT})\+?(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)
_DOMAIN_NUMERIC_TOKENS: frozenset[str] = frozenset({"2048", "360"})
_PURE_DIGITS_RE = re.compile(r"^[0-9]+$")


def _is_quantifier_token(token: str) -> bool:
    return bool(token) and _QUANTIFIER_TOKEN_RE.fullmatch(token) is not None


def _is_bare_count_token(token: str) -> bool:
    return bool(token) and _PURE_DIGITS_RE.fullmatch(token) is not None and token not in _DOMAIN_NUMERIC_TOKENS


def _strip_spaced_quantifiers(text: str) -> str:
    if not text:
        return ""
    return " ".join(_SPACED_QUANTIFIER_RE.sub(" ", text).split())


def _extract_ascii_tokens(text: str) -> list[str]:
    # Keep dot-splitting for filenames like bookmarks.html -> bookmarks + html; only skip pure-digit
    # integer parts of decimal units ("44" in "44.1khz") so they aren't kept as topic numbers (A-3667 #4).
    tokens: list[str] = []
    for match in re.finditer(r"[A-Za-z0-9][A-Za-z0-9_-]{1,}", text):
        tl = match.group(0).lower().lstrip("-")
        if not tl:
            continue
        if _PURE_DIGITS_RE.fullmatch(tl) and re.match(r"\.\d+", text[match.end() :]):
            continue
        tokens.append(tl)
    return tokens


def _is_prose_stopword(token: str) -> bool:
    if token in _EN_PROSE_STOPWORDS:
        return True
    parts = [p for p in re.split(r"[-_]+", token) if p]
    return bool(parts) and all(p in _EN_PROSE_STOPWORDS for p in parts)


def _fetch_hn_json(url: str, timeout: float = 8.0) -> tuple[Any | None, str | None]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8")), None
    except urllib.error.HTTPError as exc:
        try:
            code = exc.code
        finally:
            exc.close()
        if code in {403, 429}:
            return None, f"rate_limited(http {code})"
        return None, f"http_{code}"
    except (
        http.client.HTTPException,
        urllib.error.URLError,
        TimeoutError,
        OSError,
        ValueError,
    ) as exc:
        return None, f"network_error({type(exc).__name__})"


def search_hacker_news(
    query: str,
    *,
    limit: int = 5,
    cache: DiskCache | None = None,
    fetcher=_fetch_hn_json,
) -> tuple[list[dict], str | None]:
    """Round 3 community discussions via hn.algolia.com public API."""
    cleaned_query = _sanitize_query(query, max_len=200, max_tokens=20)
    if not cleaned_query:
        return [], "empty_query"
    hits = max(1, min(10, int(limit)))
    cache_key = f"{cleaned_query}|{hits}"
    if cache is not None:
        cached = cache.get("hn_search", cache_key)
        if isinstance(cached, list):
            return cached, None

    params = urllib.parse.urlencode({"query": cleaned_query, "tags": "story", "hitsPerPage": hits})
    data, err = fetcher(f"https://hn.algolia.com/api/v1/search?{params}")
    if err or not isinstance(data, dict):
        return [], err or "unavailable"

    raw_hits = data.get("hits")
    if raw_hits is not None and not isinstance(raw_hits, list):
        return [], "unavailable"

    discussions: list[dict] = []
    for hit in raw_hits or []:
        if not isinstance(hit, dict) or not hit.get("title"):
            continue
        obj_id = hit.get("objectID") or ""
        discussions.append(
            {
                "source": "hacker_news",
                "title": hit["title"],
                "points": hit.get("points", 0),
                "comments": hit.get("num_comments", 0),
                "url": hit.get("url") or f"https://news.ycombinator.com/item?id={obj_id}",
                "hn_url": f"https://news.ycombinator.com/item?id={obj_id}",
            }
        )
    if cache is not None:
        cache.set("hn_search", cache_key, discussions)
    return discussions, None


def expand_keywords(need: str, lang: str = "") -> dict[str, Any]:
    """Expand a user need into the 4 discovery-playbook categories + ZH->EN translations."""
    raw = " ".join(_CONTROL_RE.sub(" ", need if isinstance(need, str) else "").split())
    stripped = _strip_spaced_quantifiers(raw)
    raw_ascii = _extract_ascii_tokens(raw)
    stripped_ascii = _extract_ascii_tokens(stripped)
    non_quantifier = [
        t
        for t in stripped_ascii
        if not _is_quantifier_token(t) and not _is_bare_count_token(t)
    ]
    connector_filtered = [t for t in non_quantifier if t not in _CONNECTOR_STOPWORDS]
    selected_ascii = connector_filtered
    if len(raw.split()) > 6 and selected_ascii:
        filtered_ascii = [t for t in selected_ascii if not _is_prose_stopword(t)]
        selected_ascii = filtered_ascii or selected_ascii
    translated: list[str] = []
    # Expand Chinese hints in the order they appear in the user's query (not dict order),
    # so "图片压缩" puts image/photo before compress/archive in the top-3 core query.
    matched_hints = [
        (raw.find(zh), -len(zh), dict_order, en_list)
        for dict_order, (zh, en_list) in enumerate(ZH_EN_HINTS.items())
        if raw.find(zh) >= 0
    ]
    matched_hints.sort(key=lambda item: (item[0], item[1], item[2]))
    for _pos, _neg_len, _order, en_list in matched_hints:
        for word in en_list:
            if word not in translated and word not in selected_ascii:
                translated.append(word)

    if not selected_ascii and not translated:
        selected_ascii = non_quantifier or stripped_ascii or raw_ascii

    base_terms = list(dict.fromkeys([*selected_ascii, *translated]))
    core_terms = base_terms[:3]
    core_raw = " ".join(core_terms) if core_terms else raw
    core = _sanitize_query(core_raw, max_len=120, max_tokens=8)
    narrow_core = (
        _sanitize_query(" ".join(base_terms[:2]), max_len=80, max_tokens=4)
        if len(base_terms) >= 2
        else ""
    )
    first_term = _sanitize_query(base_terms[0] if base_terms else core, max_len=60, max_tokens=4)

    safe_lang = _sanitize_lang(lang)
    lang_part = f" language:{safe_lang}" if safe_lang else ""
    function_terms = [core, f"{core} tool", f"{core} library"] if core else []
    domain_terms = [f"awesome {first_term}", f"{core} self-hosted", f"{core} open-source"] if core else []
    mechanism_terms = [f"{core} cli", f"{core} plugin", f"{core} api"] if core else []
    alternative_terms = [f"{core} alternative", f"{core} alternatives{lang_part}"] if core else []

    raw_queries = (
        _sanitize_query(f"{core}{lang_part} in:name,description,topics archived:false", max_len=256),
        (
            _sanitize_query(f"{narrow_core}{lang_part} in:name,description,topics archived:false", max_len=256)
            if narrow_core and narrow_core != core
            else ""
        ),
        _sanitize_query(f"awesome {first_term} archived:false", max_len=256) if first_term else "",
        _sanitize_query(f"{core} plugin OR extension OR cli{lang_part}", max_len=256),
    )
    queries = list(dict.fromkeys(q for q in raw_queries if q)) if core else []
    return {
        "raw_need": raw,
        "english_terms": base_terms,
        "categories": {
            "function": function_terms,
            "domain": domain_terms,
            "mechanism": mechanism_terms,
            "alternative": alternative_terms,
        },
        "queries": queries,
    }


def build_manual_checklist(expanded: dict[str, Any], lang: str = "") -> list[dict[str, str]]:
    """Copy-pasteable search links when network/API is unavailable (never invent repos)."""
    raw_terms = expanded.get("english_terms")
    terms_str = " ".join(str(t) for t in raw_terms) if isinstance(raw_terms, list) else ""
    raw_need = str(expanded.get("raw_need") or "")
    core = (
        _sanitize_query(terms_str, max_len=80, max_tokens=10)
        or _sanitize_query(raw_need[:80], max_len=80, max_tokens=10)
    )
    enc = urllib.parse.quote_plus(core)
    safe_lang = _sanitize_lang(lang)
    lang_q = f"+language%3A{urllib.parse.quote_plus(safe_lang)}" if safe_lang else ""
    return [
        {
            "round": "round1_github_repos",
            "label": "GitHub Repositories",
            "url": f"https://github.com/search?q={enc}+stars%3A%3E50{lang_q}&type=repositories",
        },
        {
            "round": "round1_github_code",
            "label": "GitHub Code",
            "url": f"https://github.com/search?q={enc}{lang_q}&type=code",
        },
        {
            "round": "round2_pypi",
            "label": "PyPI Search",
            "url": f"https://pypi.org/search/?q={enc}",
        },
        {
            "round": "round2_npm",
            "label": "npm Search",
            "url": f"https://www.npmjs.com/search?q={enc}",
        },
        {
            "round": "round2_crates",
            "label": "crates.io Search",
            "url": f"https://crates.io/search?q={enc}",
        },
        {
            "round": "round3_github_issues",
            "label": "GitHub Issues (PR welcome)",
            "url": f"https://github.com/search?q={enc}+is%3Aissue&type=issues",
        },
        {
            "round": "round3_hn",
            "label": "Hacker News Discussions",
            "url": f"https://hn.algolia.com/?q={enc}",
        },
    ]


def run_three_round_research(
    need: str,
    *,
    lang: str = "",
    limit: int = 6,
    cache: DiskCache | None = None,
    gh_search=search_repositories,
    gh_issues=search_issues,
    npm_search=search_npm,
    crates_search=search_crates,
    pypi_lookup=lookup_pypi,
    hn_search=search_hacker_news,
) -> dict[str, Any]:
    """Execute full 3-round research dossier with provenance, warnings, and offline checklist."""
    cleaned = need.strip() if isinstance(need, str) else ""
    if not cleaned:
        msg = "Field `need` must be a non-empty string"
        raise ValueError(msg)

    cap = max(1, min(10, int(limit)))
    safe_lang = _sanitize_lang(lang)
    expanded = expand_keywords(cleaned, lang=safe_lang)
    core_query = _sanitize_query(
        " ".join(expanded["english_terms"][:4]) or cleaned,
        max_len=120,
        max_tokens=8,
    )
    if not core_query:
        msg = "Field `need` must contain searchable terms"
        raise ValueError(msg)
    warnings: list[str] = []

    # Round 1: GitHub repositories (primary + narrow backoff + plugin/cli mechanism query when present)
    merged_repos: dict[str, dict[str, Any]] = {}
    provenance: dict[str, list[str]] = {}
    total_errors = 0
    all_queries = expanded["queries"]
    round1_queries = (
        [all_queries[0], all_queries[1], all_queries[-1]]
        if len(all_queries) >= 4
        else all_queries[:3]
    )
    for q in round1_queries:
        rows, err = gh_search(q, limit=cap, cache=cache)
        if err:
            total_errors += 1
            warnings.append(f"round1:github({q}): {err}")
        for row in rows or []:
            if not isinstance(row, dict) or not isinstance(row.get("repo"), str) or not row["repo"]:
                continue
            key = row["repo"].lower()
            provenance.setdefault(key, []).append(f"round1:github:{q}")
            if key not in merged_repos:
                merged_repos[key] = row

    # Round 2: Ecosystem packages (npm + crates.io + direct PyPI candidate check)
    npm_pkgs, npm_err = npm_search(core_query, limit=min(4, cap), cache=cache)
    if npm_err:
        total_errors += 1
        warnings.append(f"round2:npm: {npm_err}")
    crates_pkgs, crates_err = crates_search(core_query, limit=min(4, cap), cache=cache)
    if crates_err:
        total_errors += 1
        warnings.append(f"round2:crates.io: {crates_err}")

    pypi_pkgs: list[dict] = []
    if expanded["english_terms"]:
        candidate_pkg = "-".join(expanded["english_terms"][:2])
        pkg, pypi_err = pypi_lookup(candidate_pkg, cache=cache)
        if pkg is not None:
            pypi_pkgs.append(pkg)
        elif pypi_err and pypi_err != "http_404":
            total_errors += 1
            warnings.append(f"round2:pypi({candidate_pkg}): {pypi_err}")

    # Round 3: People / issue archaeology (GitHub issues + Hacker News)
    issues, issue_err = gh_issues(core_query, limit=5, cache=cache)
    if issue_err:
        total_errors += 1
        warnings.append(f"round3:github_issues: {issue_err}")
    discussions, hn_err = hn_search(core_query, limit=5, cache=cache)
    if hn_err:
        total_errors += 1
        warnings.append(f"round3:hacker_news: {hn_err}")

    # Boost PR-welcome signal if round-3 issue archaeology found an open PR-welcome issue on a candidate.
    issue_welcome_repos = {
        i["repo"].lower()
        for i in (issues or [])
        if isinstance(i, dict) and i.get("pr_welcome") and isinstance(i.get("repo"), str) and i["repo"]
    }
    round2_has_hits = bool(npm_pkgs or crates_pkgs or pypi_pkgs)
    candidates: list[dict[str, Any]] = []
    for key, raw in list(merged_repos.items())[:cap]:
        enriched = dict(raw)
        if key in issue_welcome_repos:
            enriched["prs_welcome"] = True
        scored = score_candidate(enriched, need=cleaned)
        scored["found_via"] = provenance.get(key, [])
        scored["has_ecosystem_hits"] = round2_has_hits
        candidates.append(scored)

    checklist = build_manual_checklist(expanded, lang=safe_lang)
    needs_more_breadth = len(candidates) < 3
    search_complete = bool(total_errors == 0)
    search_failed = bool(total_errors > 0)

    return {
        "need": cleaned,
        "lang": safe_lang,
        "expanded_keywords": expanded,
        "queries": expanded["queries"],
        "rounds": {
            "round1_github": {"count": len(merged_repos), "queries": expanded["queries"][:3]},
            "round2_ecosystem": {
                "npm": npm_pkgs,
                "crates": crates_pkgs,
                "pypi": pypi_pkgs,
            },
            "round3_people": {
                "github_issues": issues,
                "discussions": discussions,
            },
        },
        "candidates": candidates,
        "packages": [*npm_pkgs, *crates_pkgs, *pypi_pkgs],
        "has_ecosystem_hits": round2_has_hits,
        "manual_checklist": checklist,
        "needs_wider_search": needs_more_breadth,
        "search_complete": search_complete,
        "search_failed": search_failed,
        "warnings": warnings,
    }
