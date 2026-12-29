"""Package ecosystem discovery provider (PyPI / npm / crates.io) with graceful unavailable fallback."""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from server.cache import DiskCache

USER_AGENT = "reuse-before-build-evidence/1.3.5 (+https://github.com/1-dcjiang/reuse-before-build)"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_PACKAGE_NAME_LEN = 214
PKG_NAME_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?\Z")
_CONTROL_AND_QUOTE_RE = re.compile(r"[\x00-\x1f\x7f\"']+")

_PYPI_CLASSIFIER_SPDX: dict[str, str] = {
    "mit license": "MIT",
    "apache software license": "Apache-2.0",
    "bsd license": "BSD-3-Clause",
    "isc license (iscl)": "ISC",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "gnu general public license v2 (gplv2)": "GPL-2.0-only",
    "gnu general public license v2 or later (gplv2+)": "GPL-2.0-or-later",
    "gnu general public license v3 (gplv3)": "GPL-3.0-only",
    "gnu general public license v3 or later (gplv3+)": "GPL-3.0-or-later",
    "gnu lesser general public license v2 (lgplv2)": "LGPL-2.1-only",
    "gnu lesser general public license v2 or later (lgplv2+)": "LGPL-2.1-or-later",
    "gnu lesser general public license v3 (lgplv3)": "LGPL-3.0-only",
    "gnu lesser general public license v3 or later (lgplv3+)": "LGPL-3.0-or-later",
    "gnu affero general public license v3": "AGPL-3.0-only",
    "gnu affero general public license v3 or later (agplv3+)": "AGPL-3.0-or-later",
    "eclipse public license 2.0 (epl-2.0)": "EPL-2.0",
    "the unlicense (unlicense)": "Unlicense",
    "zlib/libpng license": "Zlib",
    "cc0 1.0 universal (cc0 1.0) public domain dedication": "CC0-1.0",
    "0bsd": "0BSD",
}


def _sanitize_search_query(query: Any, max_len: int = 128) -> str:
    if not isinstance(query, str):
        return ""
    cleaned = _CONTROL_AND_QUOTE_RE.sub(" ", query)
    tokens: list[str] = []
    for tok in cleaned.split():
        stripped = tok.lstrip("-")
        if not stripped:
            continue
        tokens.append(stripped)
        if len(tokens) >= 20:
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


def _safe_http_url(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = val.strip()
    if not cleaned or cleaned.upper() == "UNKNOWN":
        return None
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        return None
    try:
        parsed = urllib.parse.urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    return cleaned


def _fetch_json(url: str, timeout: float = 8.0) -> tuple[Any | None, str | None]:
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError(f"Unsupported URL scheme: {parsed.scheme!r}")
        req = urllib.request.Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            raw = resp.read(MAX_RESPONSE_BYTES)
            return json.loads(raw.decode("utf-8")), None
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


def _spdx_from_pypi_classifiers(classifiers: Any) -> str | None:
    if not isinstance(classifiers, list):
        return None
    for item in classifiers:
        if not isinstance(item, str) or not item.startswith("License ::"):
            continue
        leaf = item.split("::")[-1].strip().lower()
        if leaf in _PYPI_CLASSIFIER_SPDX:
            return _PYPI_CLASSIFIER_SPDX[leaf]
    return None


def _extract_pypi_license(info: dict[str, Any]) -> str:
    lic_expr = info.get("license_expression")
    if isinstance(lic_expr, str):
        cleaned_expr = lic_expr.strip()
        if cleaned_expr and cleaned_expr.upper() != "UNKNOWN":
            return cleaned_expr

    lic_raw = info.get("license")
    classifier_spdx = _spdx_from_pypi_classifiers(info.get("classifiers"))
    if isinstance(lic_raw, str):
        cleaned = lic_raw.strip()
        is_unknown = not cleaned or cleaned.upper() == "UNKNOWN"
        is_prose = "\n" in cleaned or "\r" in cleaned or len(cleaned) > 64 or "permission is hereby granted" in cleaned.lower()
        if not is_unknown and not is_prose:
            return cleaned
        if classifier_spdx:
            return classifier_spdx
        return "unavailable"

    return classifier_spdx or "unavailable"


def search_npm(
    query: str,
    *,
    limit: int = 4,
    cache: DiskCache | None = None,
    fetcher=_fetch_json,
) -> tuple[list[dict], str | None]:
    cleaned = _sanitize_search_query(query, max_len=128)
    if not cleaned:
        return [], None
    size = max(1, min(10, int(limit)))
    cache_key = f"{cleaned}|{size}"
    if cache is not None:
        cached = cache.get("npm_search", cache_key)
        if isinstance(cached, list):
            return cached, None

    params = urllib.parse.urlencode({"text": cleaned, "size": size})
    data, err = fetcher(f"https://registry.npmjs.org/-/v1/search?{params}")
    if err or not isinstance(data, dict):
        return [], err or "unavailable"

    objects = data.get("objects")
    if not isinstance(objects, list):
        return [], "unavailable"

    results: list[dict] = []
    for obj in objects:
        if not isinstance(obj, dict):
            continue
        pkg = obj.get("package")
        if not isinstance(pkg, dict) or not pkg.get("name"):
            continue
        links = pkg.get("links")
        if not isinstance(links, dict):
            links = {}
        pkg_name = str(pkg["name"])
        encoded_pkg = urllib.parse.quote(pkg_name, safe="@/")
        repo_url = (
            _safe_http_url(links.get("repository"))
            or _safe_http_url(links.get("npm"))
            or f"https://www.npmjs.com/package/{encoded_pkg}"
        )
        results.append(
            {
                "registry": "npm",
                "name": pkg_name,
                "version": pkg.get("version") or "unavailable",
                "description": pkg.get("description") or "",
                "url": repo_url,
            }
        )
    if cache is not None:
        cache.set("npm_search", cache_key, results)
    return results, None


def lookup_pypi(
    package_name: str,
    *,
    cache: DiskCache | None = None,
    fetcher=_fetch_json,
) -> tuple[dict | None, str | None]:
    name = package_name.strip(" \t") if isinstance(package_name, str) else ""
    if not name or len(name) > MAX_PACKAGE_NAME_LEN or not PKG_NAME_RE.match(name):
        return None, "invalid_package_name"
    if cache is not None:
        cached = cache.get("pypi_pkg", name.lower())
        if isinstance(cached, dict):
            return cached, None

    encoded = urllib.parse.quote(name, safe="")
    data, err = fetcher(f"https://pypi.org/pypi/{encoded}/json")
    if err or not isinstance(data, dict):
        return None, err or "unavailable"

    info = data.get("info")
    if not isinstance(info, dict):
        return None, "unavailable"

    raw_project_urls = info.get("project_urls")
    project_urls: dict[str, str] = (
        {
            k.strip().lower(): v.strip()
            for k, v in raw_project_urls.items()
            if isinstance(k, str) and isinstance(v, str) and v.strip()
        }
        if isinstance(raw_project_urls, dict)
        else {}
    )
    home_page = info.get("home_page")
    home_page_clean = home_page.strip() if isinstance(home_page, str) else ""
    repo_url = (
        _safe_http_url(project_urls.get("source"))
        or _safe_http_url(project_urls.get("source code"))
        or _safe_http_url(project_urls.get("repository"))
        or _safe_http_url(project_urls.get("homepage"))
        or _safe_http_url(project_urls.get("home"))
        or _safe_http_url(home_page_clean)
        or f"https://pypi.org/project/{encoded}/"
    )
    record = {
        "registry": "pypi",
        "name": info.get("name") or name,
        "version": info.get("version") or "unavailable",
        "license": _extract_pypi_license(info),
        "description": info.get("summary") or "",
        "url": repo_url,
    }
    if cache is not None:
        cache.set("pypi_pkg", name.lower(), record)
    return record, None


def search_crates(
    query: str,
    *,
    limit: int = 4,
    cache: DiskCache | None = None,
    fetcher=_fetch_json,
) -> tuple[list[dict], str | None]:
    """Search Rust crates.io public API with graceful unavailable degradation."""
    cleaned = _sanitize_search_query(query, max_len=128)
    if not cleaned:
        return [], None
    per_page = max(1, min(10, int(limit)))
    cache_key = f"{cleaned}|{per_page}"
    if cache is not None:
        cached = cache.get("crates_search", cache_key)
        if isinstance(cached, list):
            return cached, None

    params = urllib.parse.urlencode({"q": cleaned, "per_page": per_page})
    data, err = fetcher(f"https://crates.io/api/v1/crates?{params}")
    if err or not isinstance(data, dict):
        return [], err or "unavailable"

    crates = data.get("crates")
    if not isinstance(crates, list):
        return [], "unavailable"

    results: list[dict] = []
    for crate in crates:
        if not isinstance(crate, dict) or not crate.get("name"):
            continue
        crate_name = str(crate["name"])
        encoded_crate = urllib.parse.quote(crate_name, safe="")
        repo_url = (
            _safe_http_url(crate.get("repository"))
            or f"https://crates.io/crates/{encoded_crate}"
        )
        results.append(
            {
                "registry": "crates.io",
                "name": crate_name,
                "version": crate.get("newest_version") or "unavailable",
                "downloads": crate.get("downloads", "unavailable"),
                "description": crate.get("description") or "",
                "url": repo_url,
            }
        )
    if cache is not None:
        cache.set("crates_search", cache_key, results)
    return results, None
