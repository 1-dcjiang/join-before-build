#!/usr/bin/env python3
"""Local evidence workbench HTTP server (127.0.0.1 only by default).

Security boundaries (v1.3.0 §8):
- Defaults strictly to bind `127.0.0.1`.
- Enabling `--allow-lan` requires an explicit bearer token (`--token` or `RBB_SERVER_TOKEN`).
- GitHub tokens are read only from environment variables, never logged or persisted.
- Rate-limited or unreachable upstreams degrade cleanly to `unavailable` — never guessed.

Endpoints:
    POST /api/discover      {need, lang?, limit=6} -> {queries[], candidates[], packages[]}
    POST /api/score         {repo, need?}          -> {repo, scores{}, gate, evidence{}, candidate}
    POST /api/verdict       {candidates[], need?}  -> {verdict, reason, next_action, record, markdown}
    POST /api/verify        {slug, text}           -> {ok, digest, budget, issues[]}
    GET  /api/pack/{slug}                          -> {entry, content, files}
    POST /api/recheck       {markdown|record}      -> {stale, candidates[]}
"""

from __future__ import annotations

import argparse
import hmac
import json
import mimetypes
import os
import re
import socket
import sys
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import unquote, urlparse

from compiler.budgets import measure_field
from compiler.canonical import (
    ROOT,
    block_hash,
    extract_invariants_inner,
    load_canonical,
    sha256_text,
)
from compiler.compile import compile_all
from compiler.renderers.cursor_mdc import validate_mdc_frontmatter
from compiler.renderers.skill_dir import validate_skill_frontmatter
from server.audit import audit_local_repo, scan_untrusted_red_flags
from server.cache import DiskCache
from server.providers.github import (
    fetch_repository,
    fetch_repository_deep,
    search_issues,
    search_repositories,
)
from server.providers.packages import lookup_pypi, search_crates, search_npm
from server.research import run_three_round_research, search_hacker_news
from server.retrieval import run_agent_discovery
from server.scoring import (
    build_verdict_record,
    check_verdict_staleness,
    export_verdict_markdown,
    extract_verdict_from_markdown,
    score_candidate,
)
from workshop.checker import check_skill
from workshop.packager import compile_generic_skill
from workshop.sandbox import run_sandbox
from workshop.scaffold import render_skill_files
from workshop.templates import list_templates

WEB_DIR = ROOT / "web"
MAX_BODY_BYTES = 1_048_576
_GATE_SEVERITY = {"unavailable": 0, "green": 1, "yellow": 2, "red": 3}
_HOST_HEADER_RE = re.compile(r"^([A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])(?::(\d{1,5}))?$")
_DRIVE_REL_RE = re.compile(r"^[A-Za-z]:(?![\\/])")


def validate_workspace_path(raw: str, workspace_root: Path) -> Path:
    """Validate and resolve a user-supplied path strictly within `workspace_root`."""
    s = raw.strip()
    if not s:
        raise ValueError("`path` must not be empty")
    if "\x00" in s:
        raise PermissionError("NUL bytes are forbidden in path")
    if len(s) >= 2 and s[0] in ("\\", "/") and s[1] in ("\\", "/"):
        raise PermissionError("UNC paths are forbidden")
    if _DRIVE_REL_RE.match(s):
        raise PermissionError("drive-relative paths are forbidden")
    if s.startswith("\\") or (os.name == "nt" and s.startswith("/")):
        raise PermissionError("drive-less rooted paths are forbidden")
    ws_root = workspace_root.resolve()
    candidate = Path(s)
    resolved = candidate.resolve() if candidate.is_absolute() else (ws_root / candidate).resolve()
    if not resolved.is_relative_to(ws_root):
        raise PermissionError("path must stay within workspace root")
    return resolved


def _parse_limit(raw: Any, *, default: int = 6, minimum: int = 1, maximum: int = 50) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        msg = "`limit` must be an integer"
        raise ValueError(msg)
    if not (minimum <= raw <= maximum):
        msg = f"`limit` must be between {minimum} and {maximum}"
        raise ValueError(msg)
    return raw


def _parse_bool(body: dict[str, Any], key: str, *, default: bool = False) -> bool:
    if key not in body:
        return default
    val = body[key]
    if not isinstance(val, bool):
        msg = f"`{key}` must be a boolean"
        raise ValueError(msg)
    return val


def _parse_optional_bool(body: dict[str, Any], key: str) -> bool | None:
    if key not in body or body[key] is None:
        return None
    val = body[key]
    if not isinstance(val, bool):
        msg = f"`{key}` must be a boolean or null"
        raise ValueError(msg)
    return val


def _parse_optional_str_list(body: dict[str, Any], key: str) -> list[str] | None:
    raw = body.get(key)
    if raw is None:
        return None
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        msg = f"`{key}` must be a list of strings"
        raise ValueError(msg)
    return raw


def _worst_gate(first: str, second: str) -> str:
    return first if _GATE_SEVERITY.get(first, 0) >= _GATE_SEVERITY.get(second, 0) else second


def _parse_host_header(raw: str) -> str | None:
    val = raw.strip()
    if not val or any(ch in val for ch in (" ", "\t", "@", "/", "\\", "?", "#")):
        return None
    m = _HOST_HEADER_RE.match(val)
    if not m:
        return None
    host_part, port_part = m.group(1), m.group(2)
    if port_part is not None:
        port = int(port_part)
        if not (1 <= port <= 65535):
            return None
    return host_part.strip("[]").lower()


def verify_host_text(slug: str, text: str, root: Path = ROOT) -> dict[str, Any]:
    """Verify an artifact text against the host's budget, frontmatter, and canonical invariants."""
    sources = load_canonical(root)
    host = next((h for h in sources.registry["hosts"] if h["slug"] == slug), None)
    if host is None:
        return {
            "ok": False,
            "digest": sha256_text(text),
            "budget": None,
            "issues": [f"unknown host slug: {slug}"],
        }

    issues: list[str] = []
    digest = sha256_text(text)

    # 1. Invariants block integrity
    valid_invariants = {sources.en_invariants_sha256, sources.zh_invariants_sha256}
    try:
        inner = extract_invariants_inner(text)
        got_inv = block_hash(inner)
        if got_inv not in valid_invariants:
            issues.append("invariants_hash_mismatch")
    except ValueError:
        issues.append("missing_invariants_block")

    # 2. Frontmatter validity (for variants requiring frontmatter)
    variant = host["variant"]
    if variant == "skill_dir" and not validate_skill_frontmatter(text):
        issues.append("invalid_skill_frontmatter")
    elif variant == "cursor_mdc" and not validate_mdc_frontmatter(text):
        issues.append("invalid_cursor_mdc_frontmatter")

    # 3. Budget check
    budget_cfg = host.get("budget") or {"unit": "chars", "field": "file", "limit": 32000}
    try:
        used = measure_field(text, str(budget_cfg["field"]), str(budget_cfg["unit"]))
    except ValueError as exc:
        used = len(text)
        issues.append(str(exc))
    limit = int(budget_cfg["limit"])
    if used > limit:
        issues.append(f"budget_exceeded({used}>{limit} {budget_cfg['unit']})")

    return {
        "ok": not issues,
        "digest": digest,
        "budget": {
            "unit": str(budget_cfg["unit"]),
            "field": str(budget_cfg["field"]),
            "limit": limit,
            "used": used,
        },
        "issues": issues,
    }


def get_host_pack(slug: str, root: Path = ROOT) -> dict[str, Any] | None:
    """Compile and return the primary content + manifest entry for one host slug."""
    try:
        compiled = compile_all(root, only_slugs={slug})
    except ValueError:
        return None
    if not compiled.manifest["entries"]:
        return None
    entry = compiled.manifest["entries"][0]
    rel = entry["path"].removeprefix("dist/")
    content = compiled.files[rel].decode("utf-8")
    return {
        "entry": entry,
        "content": content,
        "files": {k: v.decode("utf-8") for k, v in compiled.files.items() if k != "manifest.json"},
    }


class EvidenceService:
    """Injectable service layer used by both the HTTP server and tests."""

    def __init__(
        self,
        *,
        root: Path = ROOT,
        workspace_root: Path | str | None = None,
        cache: DiskCache | None = None,
        gh_search=search_repositories,
        gh_repo=fetch_repository,
        gh_repo_deep=fetch_repository_deep,
        gh_issues=search_issues,
        npm_search=search_npm,
        crates_search=search_crates,
        pypi_lookup=lookup_pypi,
        hn_search=search_hacker_news,
        gh_readme=None,
        gh_repo_meta=None,
        gh_pool_fetcher=None,
    ) -> None:
        self.root = Path(root)
        env_ws = os.environ.get("RBB_WORKSPACE", "").strip()
        raw_ws = workspace_root if workspace_root is not None else (env_ws or None)
        if raw_ws is not None:
            ws_text = str(raw_ws).strip()
            if (
                "\x00" in ws_text
                or (len(ws_text) >= 2 and ws_text[0] in ("\\", "/") and ws_text[1] in ("\\", "/"))
                or _DRIVE_REL_RE.match(ws_text)
            ):
                msg = "UNC paths, drive-relative paths, and NUL bytes are forbidden in workspace_root"
                raise ValueError(msg)
            self.workspace_root = Path(ws_text).resolve()
        else:
            self.workspace_root = Path(root).resolve()
        self.cache = cache if cache is not None else DiskCache()
        self._gh_search = gh_search
        self._gh_repo = gh_repo
        self._gh_repo_deep = gh_repo_deep
        self._gh_issues = gh_issues
        self._npm_search = npm_search
        self._crates_search = crates_search
        self._pypi_lookup = pypi_lookup
        self._hn_search = hn_search
        self._gh_readme = gh_readme
        self._gh_repo_meta = gh_repo_meta
        self._gh_pool_fetcher = gh_pool_fetcher

    def discover_agent(self, need: str, lang: str = "", limit: int = 6) -> dict[str, Any]:
        """Compact README-grounded retrieval for MCP/LLM agents (Evidence UI uses discover())."""
        is_default_gh = self._gh_search is search_repositories
        readme_fetcher = self._gh_readme
        if readme_fetcher is None and not is_default_gh:
            readme_fetcher = lambda url: ({}, "no_readme_fetcher_injected")  # noqa: E731
        return run_agent_discovery(
            need,
            lang=lang,
            limit=limit,
            cache=self.cache,
            gh_search=None if is_default_gh else self._gh_search,
            pool_fetcher=self._gh_pool_fetcher,
            readme_fetcher=readme_fetcher,
            repo_fetcher=self._gh_repo_meta,
            npm_search=self._npm_search,
            crates_search=self._crates_search,
        )

    def discover(self, need: str, lang: str = "", limit: int = 6) -> dict[str, Any]:
        return run_three_round_research(
            need,
            lang=lang,
            limit=limit,
            cache=self.cache,
            gh_search=self._gh_search,
            gh_issues=self._gh_issues,
            npm_search=self._npm_search,
            crates_search=self._crates_search,
            pypi_lookup=self._pypi_lookup,
            hn_search=self._hn_search,
        )

    def score(self, repo: str, need: str = "") -> dict[str, Any]:
        raw, err = self._gh_repo(repo, cache=self.cache)
        scored = score_candidate(raw, need=need)
        return {
            "repo": scored["repo"],
            "scores": scored["scores"],
            "gate": scored["gate"],
            "evidence": scored["evidence"],
            "candidate": scored,
            "warning": err,
        }

    def resolve_workspace_path(self, raw_path: Any) -> str:
        """Resolve a local path strictly inside `self.workspace_root`, rejecting unsafe paths pre-resolve."""
        if raw_path is None:
            return ""
        if not isinstance(raw_path, str):
            raise ValueError("`path` must be a string")
        if not raw_path.strip():
            return ""
        return str(validate_workspace_path(raw_path, self.workspace_root))

    def verdict(
        self,
        candidates: list[dict[str, Any]],
        need: str = "",
        queries: list[str] | None = None,
        *,
        search_complete: bool | None = None,
        search_failed: bool = False,
        warnings: list[str] | None = None,
        has_ecosystem_hits: bool | None = None,
    ) -> dict[str, Any]:
        if not isinstance(candidates, list) or not all(isinstance(c, dict) for c in candidates):
            msg = "`candidates` must be a list of objects"
            raise ValueError(msg)
        record = build_verdict_record(
            need=need,
            queries=queries or [],
            candidates=candidates,
            search_complete=search_complete,
            search_failed=search_failed,
            warnings=warnings,
            has_ecosystem_hits=has_ecosystem_hits,
        )
        return {
            "verdict": record["verdict"],
            "reason": record["reason"],
            "next_action": record["next_action"],
            "record": record,
            "markdown": export_verdict_markdown(record),
        }

    def verify(self, slug: str, text: str) -> dict[str, Any]:
        return verify_host_text(slug, text, root=self.root)

    def pack(self, slug: str) -> dict[str, Any] | None:
        return get_host_pack(slug, root=self.root)

    def recheck(self, payload: dict[str, Any]) -> dict[str, Any]:
        record = payload.get("record")
        if record is None and isinstance(payload.get("markdown"), str):
            record = extract_verdict_from_markdown(payload["markdown"])
        if not isinstance(record, dict):
            msg = "Provide a valid `record` object or `markdown` containing an RBB verdict JSON block"
            raise ValueError(msg)
        cands = record.get("candidates", [])
        if not isinstance(cands, list) or not all(isinstance(c, dict) for c in cands):
            msg = "`candidates` must be a list of objects"
            raise ValueError(msg)
        fresh: dict[str, dict[str, Any]] = {}
        for cand in cands:
            repo = str(cand.get("repo") or "").strip()
            if not repo:
                continue
            try:
                meta, err = self._gh_repo(repo, cache=None)
            except ValueError:
                continue
            if err:
                fresh[repo] = {"error": err}
            elif isinstance(meta, dict):
                fresh[repo] = meta
        return check_verdict_staleness(record, fresh)

    def audit(
        self,
        *,
        repo: str = "",
        path: str = "",
        readme: str = "",
        need: str = "",
    ) -> dict[str, Any]:
        """Run deep remote inspection and/or local 7-point modifiability audit + red-flag scan."""
        if not any((repo.strip(), path.strip(), readme.strip())):
            msg = "Provide at least one of `repo`, `path`, or `readme`"
            raise ValueError(msg)

        report: dict[str, Any] = {"red_flags": [], "gate": "unavailable"}
        if readme.strip():
            report["red_flags"].extend(scan_untrusted_red_flags(readme, source="provided_readme"))

        if repo.strip():
            deep, err = self._gh_repo_deep(repo.strip(), cache=self.cache)
            readme_flags = scan_untrusted_red_flags(str(deep.get("readme_text") or ""), source=f"{repo}/README")
            report["red_flags"].extend(readme_flags)
            gate_override = "red" if any(f["severity"] == "red" for f in readme_flags) else None
            scored = score_candidate(deep, need=need, gate_override=gate_override)
            report["remote"] = {
                "repo": scored["repo"],
                "releases_count": deep.get("releases_count", "unavailable"),
                "latest_release": deep.get("latest_release", "unavailable"),
                "recent_merged_prs": deep.get("recent_merged_prs", "unavailable"),
                "ci_status": deep.get("ci_status", "unavailable"),
                "root_entries": deep.get("root_entries", []),
                "candidate": scored,
                "warning": err,
                "warnings": list(deep.get("warnings") or []),
            }
            report["gate"] = _worst_gate(report["gate"], scored["gate"])

        if path.strip():
            local = audit_local_repo(path.strip())
            report["local"] = local
            report["red_flags"].extend(local["red_flags"])
            report["gate"] = _worst_gate(report["gate"], local["gate"])

        if any(f["severity"] == "red" for f in report["red_flags"]):
            report["gate"] = "red"
        return report

    def workshop_templates(self) -> dict[str, Any]:
        return {"templates": list_templates()}

    def workshop_scaffold(
        self,
        *,
        name: str,
        goal: str,
        template: str = "workflow-skill",
        license_spdx: str = "MIT",
    ) -> dict[str, Any]:
        slug, files = render_skill_files(
            name=name,
            goal=goal,
            template_id=template,
            license_spdx=license_spdx,
        )
        return {"slug": slug, "files": files}

    def _run_with_skill_target(self, path: str, skill_md: str, fn):
        if path.strip():
            return fn(Path(path.strip()))
        if not skill_md.strip():
            msg = "Provide either `path` (skill directory) or `skill_md` (SKILL.md content)"
            raise ValueError(msg)
        with tempfile.TemporaryDirectory(prefix="rbb-ws-api-") as tmp:
            root_dir = Path(tmp) / "rbb-ws-api-skill"
            root_dir.mkdir()
            (root_dir / "SKILL.md").write_text(skill_md, encoding="utf-8", newline="\n")
            return fn(root_dir)

    def workshop_check(self, *, path: str = "", skill_md: str = "", strict: bool = False) -> dict[str, Any]:
        return self._run_with_skill_target(path, skill_md, lambda p: check_skill(p, strict=strict))

    def workshop_sandbox(
        self,
        *,
        path: str = "",
        skill_md: str = "",
        strict: bool = False,
        hosts: list[str] | None = None,
    ) -> dict[str, Any]:
        return self._run_with_skill_target(
            path,
            skill_md,
            lambda p: run_sandbox(p, strict=strict, hosts=hosts),
        )

    def workshop_pack(
        self,
        *,
        path: str = "",
        skill_md: str = "",
        hosts: list[str] | None = None,
    ) -> dict[str, Any]:
        def _do(p: Path) -> dict[str, Any]:
            compiled = compile_generic_skill(p, hosts=hosts, root=self.root)
            return {
                "manifest": compiled["manifest"],
                "files": {
                    k: v.decode("utf-8", errors="replace")
                    for k, v in compiled["files"].items()
                },
            }

        return self._run_with_skill_target(path, skill_md, _do)


class EvidenceHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: EvidenceService,
        *,
        auth_token: str = "",
        allow_lan: bool = False,
        allowed_hosts: Sequence[str] | None = None,
    ) -> None:
        self.service = service
        self.auth_token = auth_token
        self.allow_lan = allow_lan
        normalized_hosts: set[str] = set()
        for raw_host in allowed_hosts or ():
            parsed = _parse_host_header(str(raw_host))
            if parsed:
                normalized_hosts.add(parsed)
            else:
                cleaned = str(raw_host).strip().strip("[]").lower()
                if cleaned:
                    normalized_hosts.add(cleaned)
        self.allowed_hosts = normalized_hosts
        lan_hosts: set[str] = set()
        if allow_lan:
            lan_hosts.add("0.0.0.0")
            try:
                hostname = socket.gethostname().strip().lower()
            except OSError:
                hostname = ""
            if hostname:
                lan_hosts.add(hostname)
                try:
                    for info in socket.getaddrinfo(hostname, None):
                        addr = str(info[4][0]).split("%", 1)[0].strip("[]").lower()
                        if addr:
                            lan_hosts.add(addr)
                except OSError:
                    pass
        self._lan_hosts: frozenset[str] = frozenset(lan_hosts)
        super().__init__(server_address, EvidenceRequestHandler)


class EvidenceRequestHandler(BaseHTTPRequestHandler):
    server: EvidenceHTTPServer
    timeout = 30

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        # Never log Authorization headers or query secrets.
        return

    def send_response(self, code: int, message: str | None = None) -> None:
        self._response_started = True
        super().send_response(code, message)

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def _send_internal_error(self) -> None:
        if getattr(self, "_response_started", False):
            return
        try:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal server error"})
        except OSError:
            return

    def _allowed_hosts(self) -> set[str]:
        hosts = {"127.0.0.1", "localhost", "::1"}
        hosts.update(self.server.allowed_hosts)
        bound = str(self.server.server_address[0]).strip().strip("[]").lower()
        if bound and bound not in {"0.0.0.0", "::"}:
            hosts.add(bound)
        if self.server.allow_lan:
            hosts.add("0.0.0.0")
            hosts.update(self.server._lan_hosts)
            try:
                sock_name = self.connection.getsockname()
            except (OSError, AttributeError):
                sock_name = None
            if isinstance(sock_name, tuple) and sock_name:
                local_ip = str(sock_name[0]).split("%", 1)[0].strip("[]").lower()
                if local_ip:
                    hosts.add(local_ip)
                    if local_ip.startswith("::ffff:"):
                        hosts.add(local_ip[len("::ffff:") :])
        return hosts

    def _is_allowed_host(self, raw_host: str) -> bool:
        parsed_host = _parse_host_header(raw_host)
        if parsed_host is None:
            return False
        return parsed_host in self._allowed_hosts()

    def _check_host(self) -> bool:
        host_headers = self.headers.get_all("Host") or []
        if len(host_headers) != 1:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "exactly one Host header is required"})
            return False
        if not self._is_allowed_host(host_headers[0]):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden host"})
            return False
        return True

    def _is_allowed_origin(self, origin: str) -> bool:
        raw = origin.strip()
        if not raw or raw.lower() == "null":
            return False
        try:
            parsed = urlparse(raw)
            port = parsed.port
        except ValueError:
            return False
        scheme = parsed.scheme.lower()
        if scheme != "http":
            return False
        if (
            parsed.username is not None
            or parsed.password is not None
            or parsed.path != ""
            or parsed.params
            or parsed.query
            or parsed.fragment
            or parsed.netloc.endswith(":")
        ):
            return False
        default_port = 80 if scheme == "http" else 443
        effective_port = default_port if port is None else port
        if not (1 <= effective_port <= 65535) or effective_port != self.server.server_port:
            return False
        hostname = (parsed.hostname or "").strip("[]").lower()
        return hostname in self._allowed_hosts()

    def _check_origin(self, path: str) -> bool:
        origins = self.headers.get_all("Origin") or []
        if len(origins) > 1:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "multiple Origin headers are not allowed"})
            return False
        if origins and path.startswith("/api/"):
            if not self._is_allowed_origin(origins[0]):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden origin"})
                return False
        return True

    def _check_json_content_type(self) -> bool:
        raw = (self.headers.get("Content-Type") or "").strip()
        media_type = raw.split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {"error": "Content-Type must be application/json"},
            )
            return False
        return True

    def _check_auth(self) -> bool:
        expected = self.server.auth_token
        if not expected:
            return True
        auth_headers = self.headers.get_all("Authorization") or []
        if len(auth_headers) != 1:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return False
        header = auth_headers[0]
        if not header.startswith("Bearer "):
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return False
        provided = header[len("Bearer ") :].strip()
        if not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return False
        return True

    def _parse_content_length(self) -> int | None:
        if self.headers.get_all("Transfer-Encoding"):
            status = (
                HTTPStatus.BAD_REQUEST
                if self.headers.get_all("Content-Length")
                else HTTPStatus.LENGTH_REQUIRED
            )
            self._send_json(status, {"error": "Transfer-Encoding is not supported"})
            return None
        cl_headers = self.headers.get_all("Content-Length") or []
        if len(cl_headers) > 1:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "multiple Content-Length headers are not allowed"},
            )
            return None
        if not cl_headers:
            return 0
        raw_cl = cl_headers[0].strip()
        if not raw_cl or not raw_cl.isascii() or not raw_cl.isdigit():
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid Content-Length"})
            return None
        stripped = raw_cl.lstrip("0") or "0"
        if len(stripped) > 10:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "payload too large"})
            return None
        length = int(stripped)
        if length > MAX_BODY_BYTES:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "payload too large"})
            return None
        return length

    def _read_json_body(self, length: int | None = None) -> dict[str, Any] | None:
        if length is None:
            length = self._parse_content_length()
            if length is None:
                return None
        if length:
            raw = self.rfile.read(length)
            if len(raw) < length:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "incomplete request body"})
                return None
        else:
            raw = b"{}"
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
            return None
        if not isinstance(parsed, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "JSON body must be an object"})
            return None
        return parsed

    def do_GET(self) -> None:  # noqa: N802
        self._response_started = False
        try:
            self._handle_get()
        except Exception:
            self._send_internal_error()

    def _handle_get(self) -> None:
        if not self._check_host():
            return
        raw_url_path = urlparse(self.path).path
        path = unquote(raw_url_path)
        if not self._check_origin(path):
            return
        if path.startswith("/api/") and not self._check_auth():
            return
        if self._parse_content_length() is None:
            return
        if path == "/api/health":
            self._send_json(HTTPStatus.OK, {"ok": True})
            return
        if path == "/api/workshop/templates":
            self._send_json(HTTPStatus.OK, self.server.service.workshop_templates())
            return
        if path.startswith("/api/pack/"):
            slug = path[len("/api/pack/") :].strip("/")
            pack = self.server.service.pack(slug)
            if pack is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"unknown host: {slug}"})
                return
            self._send_json(HTTPStatus.OK, pack)
            return

        # Serve static web/ files safely (preventing path traversal and Windows SMB UNC paths).
        for candidate in (raw_url_path, path):
            low = candidate.lower()
            if any(tok in low for tok in ("\\", ":", "%5c", "%3a", "..", "\x00")):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                return
        web_dir = WEB_DIR.resolve()
        rel = "index.html" if path in {"", "/"} else path.lstrip("/")
        if not rel or Path(rel).is_absolute():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
            return
        target = (web_dir / rel).resolve()
        if target == web_dir or not target.is_relative_to(web_dir):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
            return
        if not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        mime, _ = mimetypes.guess_type(str(target))
        content_type = mime or "application/octet-stream"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type = f"{content_type}; charset=utf-8"
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        self._response_started = False
        try:
            self._handle_post()
        except Exception:
            self._send_internal_error()

    def _handle_post(self) -> None:
        if not self._check_host():
            return
        path = urlparse(self.path).path
        if not self._check_origin(path):
            return
        if not self._check_auth():
            return
        length = self._parse_content_length()
        if length is None:
            return
        if path.startswith("/api/") and not self._check_json_content_type():
            return
        body = self._read_json_body(length)
        if body is None:
            return
        svc = self.server.service
        try:
            if path in {"/api/discover", "/api/research"}:
                out = svc.discover(
                    str(body.get("need") or ""),
                    lang=str(body.get("lang") or ""),
                    limit=_parse_limit(body.get("limit")),
                )
            elif path == "/api/score":
                out = svc.score(str(body.get("repo") or ""), need=str(body.get("need") or ""))
            elif path == "/api/verdict":
                cands = body.get("candidates")
                if not isinstance(cands, list) or not all(isinstance(c, dict) for c in cands):
                    msg = "`candidates` must be a list of objects"
                    raise ValueError(msg)
                out = svc.verdict(
                    cands,
                    need=str(body.get("need") or ""),
                    queries=_parse_optional_str_list(body, "queries"),
                    search_complete=_parse_optional_bool(body, "search_complete"),
                    search_failed=_parse_bool(body, "search_failed", default=False),
                    warnings=_parse_optional_str_list(body, "warnings"),
                    has_ecosystem_hits=_parse_optional_bool(body, "has_ecosystem_hits"),
                )
            elif path == "/api/verify":
                out = svc.verify(str(body.get("slug") or ""), str(body.get("text") or ""))
            elif path == "/api/recheck":
                out = svc.recheck(body)
            elif path == "/api/audit":
                raw_local_path = body.get("path")
                safe_path = svc.resolve_workspace_path(raw_local_path) if raw_local_path not in (None, "") else ""
                out = svc.audit(
                    repo=str(body.get("repo") or ""),
                    path=safe_path,
                    readme=str(body.get("readme") or ""),
                    need=str(body.get("need") or ""),
                )
            elif path == "/api/workshop/scaffold":
                out = svc.workshop_scaffold(
                    name=str(body.get("name") or ""),
                    goal=str(body.get("goal") or ""),
                    template=str(body.get("template") or "workflow-skill"),
                    license_spdx=str(body.get("license") or "MIT"),
                )
            elif path in {"/api/workshop/check", "/api/workshop/sandbox", "/api/workshop/pack"}:
                if "path" in body:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "HTTP API accepts inline skill_md/files only; filesystem path is disabled for security"},
                    )
                    return
                if path == "/api/workshop/check":
                    out = svc.workshop_check(
                        skill_md=str(body.get("skill_md") or ""),
                        strict=_parse_bool(body, "strict", default=False),
                    )
                elif path == "/api/workshop/sandbox":
                    out = svc.workshop_sandbox(
                        skill_md=str(body.get("skill_md") or ""),
                        strict=_parse_bool(body, "strict", default=False),
                        hosts=_parse_optional_str_list(body, "hosts"),
                    )
                else:
                    out = svc.workshop_pack(
                        skill_md=str(body.get("skill_md") or ""),
                        hosts=_parse_optional_str_list(body, "hosts"),
                    )
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"unknown endpoint: {path}"})
                return
        except PermissionError as exc:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": str(exc)})
            return
        except (TypeError, ValueError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        self._send_json(HTTPStatus.OK, out)


def resolve_bind_config(*, allow_lan: bool, port: int, token: str) -> tuple[str, int, str]:
    effective_token = token.strip() or os.environ.get("RBB_SERVER_TOKEN", "").strip()
    if allow_lan:
        if not effective_token:
            msg = "--allow-lan requires an explicit --token or RBB_SERVER_TOKEN"
            raise ValueError(msg)
        return "0.0.0.0", port, effective_token
    return "127.0.0.1", port, effective_token


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="reuse-before-build local evidence server")
    parser.add_argument("--port", type=int, default=8787, help="Port to bind (default: 8787)")
    parser.add_argument("--allow-lan", action="store_true", help="Bind 0.0.0.0 (requires --token)")
    parser.add_argument("--token", default="", help="Bearer token (required with --allow-lan)")
    parser.add_argument(
        "--workspace",
        default="",
        help="Allowed workspace root for local audits (default: RBB_WORKSPACE or repo root)",
    )
    parser.add_argument(
        "--allowed-host",
        action="append",
        default=[],
        help="Additional allowed Host header value (repeatable)",
    )
    args = parser.parse_args(argv)

    try:
        host, port, token = resolve_bind_config(
            allow_lan=args.allow_lan,
            port=args.port,
            token=args.token,
        )
        service = EvidenceService(workspace_root=args.workspace or None)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    httpd = EvidenceHTTPServer(
        (host, port),
        service,
        auth_token=token,
        allow_lan=args.allow_lan,
        allowed_hosts=args.allowed_host,
    )
    print(f"reuse-before-build evidence server listening on http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
