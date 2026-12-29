"""GitHub public REST provider with caching and strict unavailable degradation.

Security rules (v1.3.0 §8):
- Reads GITHUB_TOKEN / GH_TOKEN only from environment variables; never logs or persists tokens.
- On rate-limit (403/429) or network errors, NEVER guesses — returns `unavailable`.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from server.cache import DiskCache

API_BASE = "https://api.github.com"
REPO_NAME_RE = re.compile(r"^(?!\.\.?/)[A-Za-z0-9_.-]+/(?!\.\.?\Z)[A-Za-z0-9_.-]+\Z")
USER_AGENT = "reuse-before-build-evidence/1.3.5"
_CONTROL_AND_QUOTE_RE = re.compile(r"[\x00-\x1f\x7f\"']+")
_LANG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_+#.-]{0,31}\Z")


def _effective_port(parsed: urllib.parse.ParseResult) -> int | None:
    if parsed.port is not None:
        return parsed.port
    scheme = parsed.scheme.lower()
    if scheme == "https":
        return 443
    if scheme == "http":
        return 80
    return None


class _AuthSafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Strip Authorization header when a redirect changes host, port, or scheme."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is None:
            return None
        old_parsed = urllib.parse.urlparse(req.full_url)
        new_parsed = urllib.parse.urlparse(urllib.parse.urljoin(req.full_url, new_req.full_url))
        same_origin = (
            old_parsed.scheme.lower() == new_parsed.scheme.lower()
            and (old_parsed.hostname or "").lower() == (new_parsed.hostname or "").lower()
            and _effective_port(old_parsed) == _effective_port(new_parsed)
        )
        if not same_origin:
            for header_name in list(new_req.headers.keys()):
                if header_name.lower() == "authorization":
                    del new_req.headers[header_name]
            for header_name in list(new_req.unredirected_hdrs.keys()):
                if header_name.lower() == "authorization":
                    del new_req.unredirected_hdrs[header_name]
        return new_req


_OPENER = urllib.request.build_opener(_AuthSafeRedirectHandler)


def _sanitize_lang(lang: Any) -> str:
    if not isinstance(lang, str):
        return ""
    cleaned = _CONTROL_AND_QUOTE_RE.sub(" ", lang).strip()
    if not cleaned:
        return ""
    candidate = cleaned.split()[0]
    if _LANG_RE.match(candidate):
        return candidate
    if ":" in candidate:
        return ""
    safe = re.sub(r"[^A-Za-z0-9_+#.-]", "", candidate).lstrip("-.")[:32]
    return safe if _LANG_RE.match(safe) else ""


def _sanitize_query(query: Any, *, max_len: int = 256, max_tokens: int = 24) -> str:
    if not isinstance(query, str):
        return ""
    cleaned = _CONTROL_AND_QUOTE_RE.sub(" ", query)
    tokens: list[str] = []
    for tok in cleaned.split():
        stripped = tok.lstrip("-")
        if not stripped:
            continue
        tokens.append(stripped)
        if len(tokens) >= max_tokens:
            break
    joined = " ".join(tokens)
    if len(joined) > max_len:
        truncated = joined[:max_len].rstrip()
        if " " in truncated and joined[max_len] != " ":
            candidate = truncated.rsplit(" ", 1)[0].rstrip()
            if candidate:
                truncated = candidate
        joined = truncated
    return joined.strip()


def _auth_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _http_get_json(url: str, timeout: float = 12.0) -> tuple[Any | None, str | None]:
    req = urllib.request.Request(url, headers=_auth_headers(), method="GET")
    try:
        with _OPENER.open(req, timeout=timeout) as resp:  # noqa: S310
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


def build_queries(need: str, lang: str = "") -> list[str]:
    """Generate three discovery-round search queries from a raw user need."""
    cleaned = _sanitize_query(need, max_len=256, max_tokens=32)
    if not cleaned:
        return []
    safe_lang = _sanitize_lang(lang)
    lang_clause = f" language:{safe_lang}" if safe_lang else ""
    tokens = [t.lstrip("-") for t in re.findall(r"[A-Za-z0-9_-]{2,}", cleaned) if t.lstrip("-")]
    core_raw = " ".join(tokens[:5]) if tokens else cleaned
    core = _sanitize_query(core_raw, max_len=120, max_tokens=8)
    if not core:
        return []
    queries = [
        _sanitize_query(f"{core}{lang_clause} archived:false", max_len=256),
        _sanitize_query(f"{core} awesome OR plugin OR cli{lang_clause}", max_len=256),
        _sanitize_query(f"{core} alternative OR tool{lang_clause}", max_len=256),
    ]
    deduped: list[str] = []
    for q in queries:
        if q and q not in deduped:
            deduped.append(q)
    return deduped


def search_repositories(
    query: str,
    *,
    limit: int = 6,
    cache: DiskCache | None = None,
    fetcher=_http_get_json,
) -> tuple[list[dict], str | None]:
    cleaned_query = _sanitize_query(query, max_len=256, max_tokens=24)
    if not cleaned_query:
        return [], "empty_query"
    per_page = max(1, min(10, int(limit)))
    cache_key = f"{cleaned_query}|{per_page}"
    if cache is not None:
        cached = cache.get("gh_search", cache_key)
        if isinstance(cached, list):
            return cached, None

    params = urllib.parse.urlencode({"q": cleaned_query, "sort": "stars", "order": "desc", "per_page": per_page})
    data, err = fetcher(f"{API_BASE}/search/repositories?{params}")
    if err or not isinstance(data, dict):
        return [], err or "unavailable"

    raw_items = data.get("items")
    if raw_items is not None and not isinstance(raw_items, list):
        return [], "unavailable"

    items: list[dict] = []
    for raw in raw_items or []:
        if not isinstance(raw, dict) or not raw.get("full_name"):
            continue
        raw_lic = raw.get("license")
        lic = raw_lic if isinstance(raw_lic, dict) else {}
        raw_topics = raw.get("topics")
        topics = [str(t) for t in raw_topics if isinstance(t, str)] if isinstance(raw_topics, list) else []
        items.append(
            {
                "repo": raw["full_name"],
                "url": raw.get("html_url") or f"https://github.com/{raw['full_name']}",
                "description": raw.get("description") or "",
                "stars": raw.get("stargazers_count", "unavailable"),
                "pushed_at": raw.get("pushed_at") or "unavailable",
                "license": lic.get("spdx_id") or lic.get("key") or "NOASSERTION",
                "open_issues": raw.get("open_issues_count", "unavailable"),
                "archived": bool(raw.get("archived", False)),
                "topics": topics,
                "default_branch": raw.get("default_branch") or "main",
            }
        )
    if data.get("incomplete_results") is True:
        return items, "incomplete_results"
    if cache is not None:
        cache.set("gh_search", cache_key, items)
    return items, None


def _has_welcome_open_issue(issues_data: Any) -> bool | str:
    """Return True only when at least one open non-PR issue carries a PR-welcome label."""
    if not isinstance(issues_data, list):
        return "unavailable"
    for issue in issues_data:
        if not isinstance(issue, dict) or issue.get("pull_request"):
            continue
        raw_labels = issue.get("labels")
        labels_list = raw_labels if isinstance(raw_labels, list) else []
        label_names = {
            str(lb.get("name", "")).lower()
            for lb in labels_list
            if isinstance(lb, dict)
        }
        if any(
            kw in name
            for name in label_names
            for kw in ("good first issue", "help wanted", "pr welcome", "contributions welcome")
        ):
            return True
    return False


def fetch_repository(
    repo: str,
    *,
    cache: DiskCache | None = None,
    fetcher=_http_get_json,
) -> tuple[dict, str | None]:
    """Fetch metadata + contributing/PR-welcome signals for `owner/name`."""
    cleaned = repo.strip(" \t") if isinstance(repo, str) else ""
    if not REPO_NAME_RE.match(cleaned):
        msg = f"Invalid repository format (expected owner/name): {repo!r}"
        raise ValueError(msg)

    if cache is not None:
        cached = cache.get("gh_repo", cleaned.lower())
        if isinstance(cached, dict):
            return cached, None

    meta, err = fetcher(f"{API_BASE}/repos/{cleaned}")
    if err or not isinstance(meta, dict):
        return {
            "repo": cleaned,
            "url": f"https://github.com/{cleaned}",
            "stars": "unavailable",
            "pushed_at": "unavailable",
            "license": "unavailable",
            "open_issues": "unavailable",
            "prs_welcome": "unavailable",
            "has_contributing": "unavailable",
            "archived": "unavailable",
            "topics": [],
            "description": "",
            "error": err or "unavailable",
        }, err or "unavailable"

    community, comm_err = fetcher(f"{API_BASE}/repos/{cleaned}/community/profile")
    has_contributing: bool | str = "unavailable"
    if not comm_err and isinstance(community, dict):
        files = community.get("files")
        if isinstance(files, dict):
            has_contributing = bool(files.get("contributing"))

    issues_data, issues_err = fetcher(f"{API_BASE}/repos/{cleaned}/issues?state=open&per_page=30")
    issue_welcome: bool | str = "unavailable" if issues_err else _has_welcome_open_issue(issues_data)
    # Only an open issue carrying a PR-welcome label confirms PRs are welcomed;
    # CONTRIBUTING.md presence is surfaced separately via has_contributing.
    if issue_welcome is True:
        prs_welcome: bool | str = True
    elif issue_welcome is False:
        prs_welcome = False
    else:
        prs_welcome = "unavailable"

    raw_lic = meta.get("license")
    lic = raw_lic if isinstance(raw_lic, dict) else {}
    raw_topics = meta.get("topics")
    topics = [str(t) for t in raw_topics if isinstance(t, str)] if isinstance(raw_topics, list) else []
    record = {
        "repo": meta.get("full_name") or cleaned,
        "url": meta.get("html_url") or f"https://github.com/{cleaned}",
        "description": meta.get("description") or "",
        "stars": meta.get("stargazers_count", "unavailable"),
        "pushed_at": meta.get("pushed_at") or "unavailable",
        "license": lic.get("spdx_id") or lic.get("key") or "NOASSERTION",
        "open_issues": meta.get("open_issues_count", "unavailable"),
        "prs_welcome": prs_welcome,
        "has_contributing": has_contributing,
        "archived": bool(meta.get("archived", False)),
        "topics": topics,
        "has_wiki_or_docs": bool(meta.get("homepage") or meta.get("has_wiki")),
    }
    if cache is not None and not comm_err and not issues_err:
        cache.set("gh_repo", cleaned.lower(), record)
    return record, None


def search_issues(
    query: str,
    *,
    repo: str = "",
    limit: int = 5,
    cache: DiskCache | None = None,
    fetcher=_http_get_json,
) -> tuple[list[dict], str | None]:
    """Round 3 people/issue archaeology via GitHub Search Issues API."""
    per_page = max(1, min(10, int(limit)))
    raw_repo = repo.strip(" \t") if isinstance(repo, str) else ""
    if raw_repo and not REPO_NAME_RE.match(raw_repo):
        return [], "invalid_repo"
    prefix = f"repo:{raw_repo} " if raw_repo else ""
    suffix = " is:issue"
    budget = max(1, 256 - len(prefix) - len(suffix))
    cleaned_query = _sanitize_query(query, max_len=budget, max_tokens=24)
    if not cleaned_query:
        return [], "empty_query"
    q = f"{prefix}{cleaned_query}{suffix}"
    cache_key = f"{q}|{per_page}"
    if cache is not None:
        cached = cache.get("gh_issues", cache_key)
        if isinstance(cached, list):
            return cached, None

    params = urllib.parse.urlencode({"q": q, "sort": "comments", "order": "desc", "per_page": per_page})
    data, err = fetcher(f"{API_BASE}/search/issues?{params}")
    if err or not isinstance(data, dict):
        return [], err or "unavailable"

    raw_items = data.get("items")
    if raw_items is not None and not isinstance(raw_items, list):
        return [], "unavailable"

    items: list[dict] = []
    for raw in raw_items or []:
        if not isinstance(raw, dict):
            continue
        repo_url = str(raw.get("repository_url") or "")
        repo_name = "/".join(repo_url.rstrip("/").split("/")[-2:]) if "/repos/" in repo_url else ""
        raw_labels = raw.get("labels")
        labels_list = raw_labels if isinstance(raw_labels, list) else []
        labels = [str(lb.get("name", "")) for lb in labels_list if isinstance(lb, dict)]
        pr_welcome = any(
            kw in lb.lower()
            for lb in labels
            for kw in ("pr welcome", "help wanted", "good first issue", "contributions welcome")
        )
        items.append(
            {
                "repo": repo_name,
                "number": raw.get("number"),
                "title": raw.get("title") or "",
                "state": raw.get("state") or "unknown",
                "comments": raw.get("comments", 0),
                "labels": labels,
                "pr_welcome": pr_welcome,
                "url": raw.get("html_url") or "",
            }
        )
    if cache is not None:
        cache.set("gh_issues", cache_key, items)
    return items, None


def fetch_repository_deep(
    repo: str,
    *,
    cache: DiskCache | None = None,
    fetcher=_http_get_json,
) -> tuple[dict[str, Any], str | None]:
    """Deep inspection: base metadata + releases + merged PRs + CI runs + root seams + README text."""
    base, err = fetch_repository(repo, cache=cache, fetcher=fetcher)
    cleaned = repo.strip(" \t")
    if err:
        return {
            **base,
            "releases_count": "unavailable",
            "latest_release": "unavailable",
            "recent_merged_prs": "unavailable",
            "ci_status": "unavailable",
            "root_entries": [],
            "readme_text": "",
            "warnings": [err],
        }, err

    warnings: list[str] = []

    releases, rel_err = fetcher(f"{API_BASE}/repos/{cleaned}/releases?per_page=3")
    if rel_err:
        warnings.append(f"releases: {rel_err}")
    if rel_err or not isinstance(releases, list):
        rel_count: int | str = "unavailable"
        latest_rel = "unavailable"
    elif not releases:
        rel_count = 0
        latest_rel = "none"
    elif isinstance(releases[0], dict):
        rel_count = len(releases)
        latest_rel = releases[0].get("tag_name") or "unavailable"
    else:
        rel_count = len(releases)
        latest_rel = "unavailable"

    pulls, pulls_err = fetcher(f"{API_BASE}/repos/{cleaned}/pulls?state=closed&sort=updated&direction=desc&per_page=5")
    if pulls_err:
        warnings.append(f"pulls: {pulls_err}")
    merged_prs: int | str = (
        sum(1 for p in pulls if isinstance(p, dict) and p.get("merged_at"))
        if isinstance(pulls, list) and not pulls_err
        else "unavailable"
    )

    runs, runs_err = fetcher(f"{API_BASE}/repos/{cleaned}/actions/runs?per_page=5")
    if runs_err:
        warnings.append(f"actions_runs: {runs_err}")
    ci_status = "unavailable"
    if not runs_err and isinstance(runs, dict) and isinstance(runs.get("workflow_runs"), list):
        wruns = runs["workflow_runs"]
        if not wruns:
            ci_status = "none"
        elif isinstance(wruns[0], dict):
            latest = wruns[0]
            ci_status = str(latest.get("conclusion") or latest.get("status") or "unknown")
        else:
            ci_status = "unavailable"

    contents, contents_err = fetcher(f"{API_BASE}/repos/{cleaned}/contents")
    if contents_err:
        warnings.append(f"contents: {contents_err}")
    root_entries = (
        sorted(str(item.get("name", "")) for item in contents if isinstance(item, dict) and item.get("name"))
        if not contents_err and isinstance(contents, list)
        else []
    )

    readme_data, readme_err = fetcher(f"{API_BASE}/repos/{cleaned}/readme")
    if readme_err:
        warnings.append(f"readme: {readme_err}")
    readme_text = ""
    if not readme_err and isinstance(readme_data, dict) and isinstance(readme_data.get("content"), str):
        try:
            readme_text = base64.b64decode(readme_data["content"]).decode("utf-8", errors="replace")
        except ValueError:
            readme_text = ""

    return {
        **base,
        "releases_count": rel_count,
        "latest_release": latest_rel,
        "recent_merged_prs": merged_prs,
        "ci_status": ci_status,
        "root_entries": root_entries,
        "readme_text": readme_text,
        "warnings": warnings,
    }, None
