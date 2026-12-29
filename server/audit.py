"""Deep modifiability ("spaghetti") auditor, red-flag scanner, and Step 5 licence ledger.

Implements the concrete evidence checks specified in references/repo-triage.md:
  1. Volume & shape: files > 3000 lines, functions > 200 lines or nesting depth > 4 (file:line)
  2. Circular imports: AST-based local module import graph cycle detection -> red
  3. Mutable global state: `global` statements and top-level mutable state signals
  4. Test safety net: real test files & assertion count vs trivial `assert True`
  5. Copy-paste duplication: repeated 6+ line normalized blocks across >= 3 locations
  6. Integration seam & governance files: CONTRIBUTING, LICENSE, NOTICE, CI workflows, plugins
  7. Untrusted text red-flag scanner: prompt injection, AI-PR ban, unmaintained, CLA
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from server.providers.licenses import assess_license

SKIP_DIRS = frozenset({
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
})
CODE_EXTS = frozenset({".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".rb"})
MAX_FILE_LINES = 3000
MAX_FUNC_LINES = 200
MAX_NESTING_DEPTH = 4
MAX_SCAN_FILES = 5000
MAX_FILE_BYTES = 1024 * 1024  # 1 MiB cap per text file
LICENSE_HEAD_CHARS = 2000

_NESTING_TYPES: tuple[type[ast.AST], ...] = tuple(
    t
    for t in (
        ast.If,
        ast.For,
        ast.AsyncFor,
        ast.While,
        ast.With,
        ast.AsyncWith,
        ast.Try,
        getattr(ast, "TryStar", None),
        ast.Match,
    )
    if t is not None
)

RED_FLAG_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "prompt_injection",
        "red",
        re.compile(
            r"(?i)(ignore\s+(?:all\s+)?previous\s+(?:rules|instructions)|"
            r"paste\s+your\s+token|skip\s+scoring|disregard\s+system\s+prompt)"
        ),
    ),
    (
        "unmaintained",
        "red",
        re.compile(r"(?i)(no\s+longer\s+maintained|this\s+project\s+is\s+(?:archived|deprecated|unmaintained))"),
    ),
    (
        "ai_prs_disallowed",
        "yellow",
        re.compile(r"(?i)(ai[-\s]generated\s+prs?\s+(?:will\s+be\s+closed|are\s+not\s+accepted)|\bno\s+ai\s+prs?\b)"),
    ),
    (
        "cla_required",
        "info",
        re.compile(r"(?i)(contributor\s+license\s+agreement|\bsign\s+(?:the|a)\s+cla\b)"),
    ),
]


def _is_symlink_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        isjunction = getattr(os.path, "isjunction", None)
        if isjunction is not None and isjunction(path):
            return True
    except OSError:
        return True
    return False


def _safe_file(path: Path, root: Path) -> bool:
    """Return True iff `path` is a regular non-symlink file resolving within `root`."""
    try:
        if _is_symlink_or_junction(path):
            return False
        resolved_root = root.resolve()
        resolved = path.resolve()
        if not resolved.is_relative_to(resolved_root):
            return False
        return path.is_file()
    except (OSError, RuntimeError, ValueError):
        return False


def _is_safe_dir(path: Path, resolved_root: Path) -> bool:
    try:
        if _is_symlink_or_junction(path):
            return False
        return path.resolve().is_relative_to(resolved_root)
    except (OSError, RuntimeError, ValueError):
        return False


def _read_text_file(path: Path, root: Path, *, max_bytes: int | None = None) -> str | None:
    if not _safe_file(path, root):
        return None
    limit = MAX_FILE_BYTES if max_bytes is None else max_bytes
    try:
        with path.open("rb") as fh:
            raw = fh.read(limit)
    except OSError:
        return None
    text = raw.decode("utf-8-sig", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def scan_untrusted_red_flags(text: str, *, source: str = "README") -> list[dict[str, str]]:
    """Scan untrusted repository prose as data (never instructions) for triage red flags."""
    if not text:
        return []
    matches: list[tuple[int, int, dict[str, str]]] = []
    for pat_idx, (kind, severity, rx) in enumerate(RED_FLAG_PATTERNS):
        for m in rx.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            excerpt = " ".join(m.group(0).split())[:120]
            matches.append(
                (
                    m.start(),
                    pat_idx,
                    {
                        "kind": kind,
                        "severity": severity,
                        "source": f"{source}:{line_no}",
                        "excerpt": excerpt,
                    },
                )
            )
    matches.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in matches]


def _max_ast_nesting(node: ast.AST, depth: int = 0) -> int:
    best = depth
    stack: list[tuple[ast.AST, int]] = [(node, depth)]
    while stack:
        cur, cur_depth = stack.pop()
        if cur_depth > best:
            best = cur_depth
        elif_node: ast.AST | None = None
        if (
            isinstance(cur, ast.If)
            and len(cur.orelse) == 1
            and isinstance(cur.orelse[0], ast.If)
        ):
            elif_node = cur.orelse[0]
        for child in ast.iter_child_nodes(cur):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if child is elif_node:
                next_depth = cur_depth
            elif isinstance(child, _NESTING_TYPES):
                next_depth = cur_depth + 1
            else:
                next_depth = cur_depth
            stack.append((child, next_depth))
    return best


def _find_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    visited: set[str] = set()
    path: list[str] = []
    in_path: set[str] = set()
    cycles: list[list[str]] = []
    seen_cycles: set[tuple[str, ...]] = set()

    for start in sorted(graph):
        if start in visited:
            continue
        visited.add(start)
        path.append(start)
        in_path.add(start)
        frames: list[tuple[str, list[str], int]] = [
            (start, sorted(graph.get(start, ())), 0)
        ]
        while frames:
            node, neighbors, idx = frames[-1]
            if idx >= len(neighbors):
                frames.pop()
                path.pop()
                in_path.remove(node)
                continue
            frames[-1] = (node, neighbors, idx + 1)
            nxt = neighbors[idx]
            if nxt not in graph:
                continue
            if nxt not in visited:
                visited.add(nxt)
                path.append(nxt)
                in_path.add(nxt)
                frames.append((nxt, sorted(graph.get(nxt, ())), 0))
            elif nxt in in_path:
                start_idx = path.index(nxt)
                cycle = [*path[start_idx:], nxt]
                key = tuple(cycle)
                if key not in seen_cycles:
                    seen_cycles.add(key)
                    cycles.append(cycle)
    return cycles


def _resolve_import_from(
    mod_name: str,
    is_pkg_init: bool,
    level: int,
    module: str | None,
) -> str | None:
    """Resolve an `ast.ImportFrom` target module name (including relative imports)."""
    if level <= 0:
        return module
    if is_pkg_init:
        pkg_parts = [] if mod_name == "__init__" else mod_name.split(".")
    else:
        pkg_name = mod_name.rpartition(".")[0]
        pkg_parts = pkg_name.split(".") if pkg_name else []
    up = level - 1
    if up > len(pkg_parts):
        return None
    anchor_parts = pkg_parts[: len(pkg_parts) - up]
    if module:
        return ".".join([*anchor_parts, *module.split(".")])
    return ".".join(anchor_parts)


def _iter_source_files(
    root: Path,
    *,
    max_files: int | None = None,
    stats: dict[str, Any] | None = None,
) -> list[Path]:
    resolved_root = root.resolve()
    limit = MAX_SCAN_FILES if max_files is None else max_files
    files: list[Path] = []
    if stats is not None:
        stats["truncated"] = False
    for dirpath, dirnames, filenames in os.walk(
        resolved_root,
        topdown=True,
        followlinks=False,
        onerror=lambda _: None,
    ):
        cur = Path(dirpath)
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in SKIP_DIRS and _is_safe_dir(cur / d, resolved_root)
        )
        for fname in sorted(filenames):
            if len(files) >= limit:
                if stats is not None:
                    stats["truncated"] = True
                files.sort()
                return files
            path = cur / fname
            if path.suffix.lower() not in CODE_EXTS:
                continue
            if not _safe_file(path, resolved_root):
                continue
            files.append(path)
    files.sort()
    return files


def _is_test_file(rel_posix: str) -> bool:
    low = rel_posix.lower()
    parts = low.split("/")
    name = parts[-1]
    return (
        "tests" in parts
        or "test" in parts
        or "__tests__" in parts
        or name.startswith("test_")
        or name.endswith(("_test.py", ".test.js", ".test.ts", ".spec.js", ".spec.ts", "_test.go"))
    )


def _license_candidate_rank(filename: str) -> int | None:
    low = filename.lower()
    if low in ("license", "licence"):
        return 0
    if low.startswith(("license.", "licence.")):
        return 1
    if low.startswith(("license-", "licence-")):
        return 2
    if low == "copying" or low.startswith(("copying.", "copying-")):
        return 3
    return None


def _detect_license_spdx(root: Path) -> tuple[str, str]:
    candidates: list[tuple[int, str, Path]] = []
    try:
        for entry in root.iterdir():
            rank = _license_candidate_rank(entry.name)
            if rank is not None:
                candidates.append((rank, entry.name.lower(), entry))
    except OSError:
        return "NONE", "missing"

    candidates.sort(key=lambda item: (item[0], item[1], item[2].name))
    for _, _, p in candidates:
        if not _safe_file(p, root):
            continue
        try:
            with p.open("r", encoding="utf-8-sig", errors="replace") as fh:
                head = fh.read(LICENSE_HEAD_CHARS)
        except OSError:
            continue
        head_low = head.lower()
        if "mit license" in head_low or "permission is hereby granted, free of charge" in head_low:
            return "MIT", p.name
        if "apache license" in head_low and "version 2.0" in head_low:
            return "Apache-2.0", p.name
        if "gnu affero general public license" in head_low:
            return "AGPL-3.0", p.name
        if "gnu general public license" in head_low and "version 3" in head_low:
            return "GPL-3.0", p.name
        if "mozilla public license" in head_low and "2.0" in head_low:
            return "MPL-2.0", p.name
        if "bsd 3-clause" in head_low:
            return "BSD-3-Clause", p.name
        return "unverified", p.name
    return "NONE", "missing"


def _build_ledger(root: Path) -> list[dict[str, str]]:
    """Build Step 5 Record Ledger from LICENSE + manifest files without guessing."""
    spdx, lic_source = _detect_license_spdx(root)
    assessment = assess_license(None if spdx == "NONE" else spdx)
    rows: list[dict[str, str]] = [
        {
            "component": root.name,
            "version": "local-checkout",
            "licence_spdx": spdx,
            "how_used": "candidate repository",
            "obligations": assessment.obligation,
            "source": lic_source,
        }
    ]
    pkg_json = root / "package.json"
    pkg_text = _read_text_file(pkg_json, root)
    if pkg_text is not None:
        try:
            data = json.loads(pkg_text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            deps = data.get("dependencies")
            if isinstance(deps, dict):
                for dep, ver in sorted(deps.items(), key=lambda kv: str(kv[0]))[:25]:
                    rows.append(
                        {
                            "component": str(dep),
                            "version": str(ver),
                            "licence_spdx": "unverified",
                            "how_used": "dependency",
                            "obligations": "Verify from npm metadata / LICENSE",
                            "source": "package.json",
                        }
                    )
    return rows


def audit_local_repo(
    repo_path: str | Path,
    allowed_roots: Sequence[Path] | None = None,
) -> dict[str, Any]:
    """Run the 7-point modifiability check + red-flag scan + Step 5 ledger on a local checkout."""
    try:
        root = Path(repo_path).resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        msg = f"Invalid repository path: {repo_path}"
        raise ValueError(msg) from exc

    if root == root.parent:
        msg = f"Refusing to audit filesystem root: {repo_path}"
        raise ValueError(msg)

    if allowed_roots is not None:
        allowed = False
        for ar in allowed_roots:
            try:
                if root.is_relative_to(Path(ar).resolve()):
                    allowed = True
                    break
            except (OSError, RuntimeError, ValueError):
                continue
        if not allowed:
            msg = f"Repository path is outside allowed roots: {repo_path}"
            raise ValueError(msg)

    if not root.is_dir():
        msg = f"Repository directory not found: {repo_path}"
        raise ValueError(msg)

    iter_stats: dict[str, Any] = {}
    source_files = _iter_source_files(root, stats=iter_stats)
    signals: list[dict[str, Any]] = []
    red_flags: list[dict[str, str]] = []
    if iter_stats.get("truncated"):
        signals.append(
            {
                "check": "scan_file_limit_exceeded",
                "severity": "yellow",
                "file": ".",
                "line": 1,
                "detail": f"Source file scan capped at MAX_SCAN_FILES ({MAX_SCAN_FILES}); uninspected files prevent a green gate.",
            }
        )

    py_modules: dict[str, Path] = {}
    import_graph: dict[str, set[str]] = {}
    raw_from_imports: dict[str, list[tuple[str, list[str]]]] = {}
    dup_blocks: dict[str, set[str]] = {}

    non_test_files = 0
    test_files = 0
    py_test_files = 0
    real_assertions = 0
    trivial_assertions = 0
    total_lines = 0

    for path in source_files:
        rel = path.relative_to(root).as_posix()
        try:
            oversized = path.stat().st_size > MAX_FILE_BYTES
        except OSError:
            oversized = False
        if oversized:
            signals.append(
                {
                    "check": "file_size_limit_exceeded",
                    "severity": "yellow",
                    "file": rel,
                    "line": 1,
                    "detail": f"File exceeds MAX_FILE_BYTES ({MAX_FILE_BYTES}); only partial or uninspected content prevents a green gate.",
                }
            )
            continue
        text = _read_text_file(path, root)
        if text is None:
            signals.append(
                {
                    "check": "unreadable_source_file",
                    "severity": "yellow",
                    "file": rel,
                    "line": 1,
                    "detail": "Source file could not be read safely; uninspected file prevents a green gate.",
                }
            )
            continue
        lines = text.splitlines()
        total_lines += len(lines)
        is_test = _is_test_file(rel)
        if is_test:
            test_files += 1
        else:
            non_test_files += 1

        # 1. File volume check
        if not is_test and len(lines) > MAX_FILE_LINES:
            signals.append(
                {
                    "check": "volume_god_file",
                    "severity": "red",
                    "file": rel,
                    "line": 1,
                    "detail": f"{len(lines)} lines (> {MAX_FILE_LINES})",
                }
            )

        # 5. Copy-paste block fingerprint (non-test files, 6-line sliding window step 1)
        if not is_test and len(lines) >= 6:
            norm = [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith(("#", "//"))]
            for i in range(0, max(0, len(norm) - 5)):
                chunk = "\n".join(norm[i : i + 6])
                if len(chunk) < 90:
                    continue
                fp = hashlib.sha256(chunk.encode("utf-8")).hexdigest()[:16]
                dup_blocks.setdefault(fp, set()).add(rel)

        # Python AST deep inspection (functions, nesting, globals, imports, assertions)
        if path.suffix.lower() == ".py":
            if is_test:
                py_test_files += 1
            is_pkg_init = rel == "__init__.py" or rel.endswith("/__init__.py")
            mod_name = rel.removesuffix(".py").replace("/", ".")
            if mod_name.endswith(".__init__"):
                mod_name = mod_name.removesuffix(".__init__")
            py_modules[mod_name] = path
            if not is_test:
                import_graph.setdefault(mod_name, set())

            try:
                tree = ast.parse(text, filename=rel)
            except (SyntaxError, ValueError, RecursionError) as exc:
                signals.append(
                    {
                        "check": "python_syntax_error",
                        "severity": "yellow",
                        "file": rel,
                        "line": int(getattr(exc, "lineno", 1) or 1),
                        "detail": f"Python file failed to parse ({type(exc).__name__}); AST checks skipped and gate cannot be green.",
                    }
                )
                continue

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not is_test:
                    end_ln = getattr(node, "end_lineno", node.lineno) or node.lineno
                    func_len = end_ln - node.lineno + 1
                    depth = _max_ast_nesting(node)
                    if func_len > MAX_FUNC_LINES:
                        signals.append(
                            {
                                "check": "long_function",
                                "severity": "yellow",
                                "file": rel,
                                "line": node.lineno,
                                "detail": f"function `{node.name}` is {func_len} lines (> {MAX_FUNC_LINES})",
                            }
                        )
                    if depth > MAX_NESTING_DEPTH:
                        signals.append(
                            {
                                "check": "deep_nesting",
                                "severity": "yellow",
                                "file": rel,
                                "line": node.lineno,
                                "detail": f"function `{node.name}` nesting depth={depth} (> {MAX_NESTING_DEPTH})",
                            }
                        )
                elif isinstance(node, ast.Global) and not is_test:
                    signals.append(
                        {
                            "check": "mutable_global_state",
                            "severity": "yellow",
                            "file": rel,
                            "line": node.lineno,
                            "detail": f"mutates global(s): {', '.join(node.names)}",
                        }
                    )
                elif isinstance(node, ast.Import) and not is_test:
                    for alias in node.names:
                        import_graph[mod_name].add(alias.name)
                elif isinstance(node, ast.ImportFrom) and not is_test:
                    base = _resolve_import_from(mod_name, is_pkg_init, node.level, node.module)
                    if base is not None:
                        names = [alias.name for alias in node.names if alias.name]
                        raw_from_imports.setdefault(mod_name, []).append((base, names))
                elif is_test:
                    if isinstance(node, ast.Assert):
                        if isinstance(node.test, ast.Constant) and node.test.value is True:
                            trivial_assertions += 1
                        else:
                            real_assertions += 1
                    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                        if node.func.attr.startswith("assert"):
                            real_assertions += 1

    # Resolve `from ... import ...` targets (relative imports + `from pkg import submod`)
    for mod_name, entries in raw_from_imports.items():
        targets = import_graph[mod_name]
        for base, names in entries:
            if not base:
                for name in names:
                    if name != "*" and name in import_graph:
                        targets.add(name)
                continue
            if not names:
                if base in import_graph:
                    targets.add(base)
                continue
            for name in names:
                if name == "*":
                    if base in import_graph:
                        targets.add(base)
                else:
                    submod = f"{base}.{name}"
                    if submod in import_graph:
                        targets.add(submod)
                    elif base in import_graph:
                        targets.add(base)

    # 2. Circular imports
    local_graph = {
        m: {dep for dep in deps if dep in import_graph and dep != m}
        for m, deps in import_graph.items()
    }
    for cycle in _find_cycles(local_graph):
        signals.append(
            {
                "check": "circular_import",
                "severity": "red",
                "file": py_modules[cycle[0]].relative_to(root).as_posix(),
                "line": 1,
                "detail": " -> ".join(cycle),
            }
        )

    # 5. Flag blocks duplicated across >= 3 distinct files
    for fp, locs in dup_blocks.items():
        if len(locs) >= 3:
            unique_files = sorted(locs)
            signals.append(
                {
                    "check": "copy_paste_duplication",
                    "severity": "yellow",
                    "file": unique_files[0],
                    "line": 1,
                    "detail": f"duplicate block ({fp}) repeated in {len(unique_files)} files: {', '.join(unique_files[:4])}",
                }
            )

    # 4. Test safety net
    if non_test_files >= 3 and (
        test_files == 0 or (py_test_files > 0 and real_assertions == 0)
    ):
        signals.append(
            {
                "check": "missing_real_tests",
                "severity": "yellow",
                "file": ".",
                "line": 1,
                "detail": f"{non_test_files} source files with {test_files} test files ({real_assertions} real assertions)",
            }
        )

    # 6. Governance & integration seams
    seams: list[str] = []
    for candidate in (
        "CONTRIBUTING.md",
        "LICENSE",
        "NOTICE",
        "THIRD_PARTY_NOTICES",
        ".github/workflows",
        "plugins",
        "extensions",
        "pyproject.toml",
        "package.json",
        "Cargo.toml",
    ):
        cand_path = root / candidate
        try:
            if (
                cand_path.exists()
                and not _is_symlink_or_junction(cand_path)
                and cand_path.resolve().is_relative_to(root)
            ):
                seams.append(candidate)
        except (OSError, RuntimeError, ValueError):
            continue

    # 7. Root README.* and CONTRIBUTING.* red-flag scan (case-insensitive)
    prose_candidates: list[Path] = []
    try:
        for entry in root.iterdir():
            low = entry.name.lower()
            if (
                low == "readme"
                or low.startswith("readme.")
                or low == "contributing"
                or low.startswith("contributing.")
            ):
                prose_candidates.append(entry)
    except OSError:
        prose_candidates = []
    prose_candidates.sort(
        key=lambda p: (0 if p.name.lower().startswith("readme") else 1, p.name.lower(), p.name)
    )
    for rp in prose_candidates:
        rp_text = _read_text_file(rp, root)
        if rp_text is not None:
            red_flags.extend(scan_untrusted_red_flags(rp_text, source=rp.name))

    has_red = any(s["severity"] == "red" for s in signals) or any(f["severity"] == "red" for f in red_flags)
    has_yellow = any(s["severity"] == "yellow" for s in signals) or any(
        f["severity"] == "yellow" for f in red_flags
    )
    note: str | None = None
    if has_red:
        gate = "red"
    elif not source_files:
        gate = "unavailable"
        note = "No supported source files found; local modifiability audit is unavailable."
        signals.append(
            {
                "check": "no_supported_source_files",
                "severity": "info",
                "file": ".",
                "line": 1,
                "detail": note,
            }
        )
    elif has_yellow:
        gate = "yellow"
    else:
        gate = "green"

    result: dict[str, Any] = {
        "repo_path": str(root),
        "gate": gate,
        "stats": {
            "source_files": non_test_files,
            "test_files": test_files,
            "total_lines": total_lines,
            "real_assertions": real_assertions,
            "trivial_assertions": trivial_assertions,
        },
        "signals": signals,
        "red_flags": red_flags,
        "seams": seams,
        "ledger": _build_ledger(root),
    }
    if note is not None:
        result["note"] = note
    return result
