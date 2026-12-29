"""Universal multi-host packager: compile ANY AI skill to any of the 54 registered hosts."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from compiler.canonical import ROOT, normalize_lf, parse_frontmatter, sha256_bytes

REGISTRY_PATH = ROOT / "hosts.registry.json"
ZIP_FIXED_TIME = (2026, 12, 25, 0, 0, 0)
NAME_RE = re.compile(r"\A[a-z0-9]+(?:-[a-z0-9]+)*\Z")
# Keep aligned with workshop/checker.py SKIP_DIRS (plus secret dirs) so skipped files are never shipped unscanned.
SKIP_DIRS = frozenset({".git", ".ssh", ".env", "__pycache__", "dist", "node_modules", ".venv", "tests"})
SENSITIVE_EXTENSIONS = frozenset({".pem", ".key", ".p12", ".pfx", ".kubeconfig"})
SENSITIVE_FILENAMES = frozenset(
    {
        ".env",
        ".git",
        ".ssh",
        "token.json",
        ".mcp.json",
        "settings.local.json",
        ".npmrc",
        ".pypirc",
        ".netrc",
    }
)
ALLOWED_TEXT_EXTENSIONS = frozenset(
    {
        ".md",
        ".mdx",
        ".txt",
        ".py",
        ".sh",
        ".bash",
        ".zsh",
        ".ps1",
        ".cmd",
        ".bat",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".conf",
        ".xml",
        ".html",
        ".css",
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".jsx",
        ".sql",
        ".csv",
        ".tsv",
        ".mdc",
        ".rst",
    }
)
_INVARIANT_PATTERNS = (
    re.compile(r"<!--\s*RBB:INVARIANTS:BEGIN\s*-->.*?<!--\s*RBB:INVARIANTS:END\s*-->", re.DOTALL),
    re.compile(r"<!--\s*RBB:INVARIANTS\s*-->.*?<!--\s*/RBB:INVARIANTS\s*-->", re.DOTALL),
)


def _validate_skill_name(name: Any) -> str:
    if not isinstance(name, str) or not name or len(name) > 64 or not NAME_RE.match(name):
        msg = f"Invalid skill name {name!r}: must be 1..64 char kebab-case (^[a-z0-9]+(-[a-z0-9]+)*$)"
        raise ValueError(msg)
    return name


def _validate_rel_path(rel: str) -> str:
    if not isinstance(rel, str) or not rel or "\\" in rel or "\x00" in rel:
        msg = f"Unsafe relative artifact path: {rel!r}"
        raise ValueError(msg)
    posix = PurePosixPath(rel)
    win = PureWindowsPath(rel)
    if posix.is_absolute() or win.drive or win.root:
        msg = f"Unsafe relative artifact path: {rel!r}"
        raise ValueError(msg)
    if any(seg in ("", ".", "..") for seg in rel.split("/")):
        msg = f"Unsafe relative artifact path: {rel!r}"
        raise ValueError(msg)
    return rel


def _measure(text: str, unit: str = "chars") -> int:
    if unit == "bytes":
        return len(text.encode("utf-8"))
    return len(text)


def _truncate_to_budget(text: str, limit: int, unit: str) -> str:
    if limit <= 0:
        return ""
    if _measure(text, unit) <= limit:
        return text
    if unit == "bytes":
        suffix = "…\n"
        suffix_len = len(suffix.encode("utf-8"))
        if limit <= 2 or limit <= suffix_len:
            return text.encode("utf-8")[:limit].decode("utf-8", errors="ignore")
        prefix = text.encode("utf-8")[: limit - suffix_len].decode("utf-8", errors="ignore").rstrip()
        return prefix + suffix
    if limit <= 2:
        return text[:limit]
    return text[: limit - 2].rstrip() + "…\n"


def _has_symlink_in_rel_path(path: Path, skill_root: Path) -> bool:
    """Return True if `path` or any ancestor inside `skill_root` is a symlink."""
    cur = path
    while cur != skill_root:
        if cur.is_symlink():
            return True
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    return False


def _is_sensitive_rel_parts(rel_parts: tuple[str, ...]) -> bool:
    for dir_part in rel_parts[:-1]:
        low = dir_part.lower()
        if low in SKIP_DIRS or low.startswith(".env.") or "credentials" in low or "secret" in low:
            return True
    name_low = rel_parts[-1].lower()
    if name_low in SENSITIVE_FILENAMES or name_low.startswith(".env."):
        return True
    if any(name_low.endswith(ext) for ext in SENSITIVE_EXTENSIONS):
        return True
    if name_low.startswith("service-account") and name_low.endswith(".json"):
        return True
    if name_low.startswith(("id_rsa", "id_ed25519")):
        return True
    if "credentials" in name_low or "secret" in name_low:
        return True
    return False


def _mask_code_spans(text: str) -> str:
    """Replace fenced code blocks and inline backtick spans with spaces of equal length."""
    chars = list(text)
    in_fence = False
    offset = 0
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped.startswith("```"):
            for idx in range(offset, offset + len(line)):
                if chars[idx] != "\n":
                    chars[idx] = " "
            in_fence = not in_fence
        elif in_fence:
            for idx in range(offset, offset + len(line)):
                if chars[idx] != "\n":
                    chars[idx] = " "
        offset += len(line)
    masked = "".join(chars)
    for match in re.finditer(r"`[^`\n]*`", masked):
        for idx in range(match.start(), match.end()):
            chars[idx] = " "
    return "".join(chars)


def _extract_invariant_blocks(body: str) -> tuple[list[str], str]:
    """Return `(invariant_blocks, body_without_invariants)` without disturbing code fences."""
    masked = _mask_code_spans(body)
    spans: list[tuple[int, int]] = []
    for pattern in _INVARIANT_PATTERNS:
        for match in pattern.finditer(masked):
            spans.append((match.start(), match.end()))
    if not spans:
        return [], body
    spans.sort()
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start < merged[-1][1]:
            continue
        merged.append((start, end))

    blocks = [body[start:end] for start, end in merged]
    remainder_parts: list[str] = []
    cursor = 0
    for start, end in merged:
        remainder_parts.append(body[cursor:start])
        cursor = end
    remainder_parts.append(body[cursor:])
    return blocks, "".join(remainder_parts)


def load_hosts_registry(root: Path = ROOT) -> list[dict]:
    data = json.loads((root / "hosts.registry.json").read_text(encoding="utf-8"))
    return list(data["hosts"])


def _strip_frontmatter(text: str) -> str:
    lines = normalize_lf(text).splitlines()
    if lines and lines[0].strip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                return "\n".join(lines[idx + 1 :]).lstrip("\n")
    return normalize_lf(text)


def _compact_for_chat(
    name: str,
    description: str,
    body: str,
    limit: int,
    unit: str = "chars",
) -> tuple[str, bool, bool]:
    """Produce a chat-box-safe prompt preserving core headings/rules and never slicing invariants.

    Returns `(text, trimmed, guardrail_overflow)`.
    """
    header = f"# {name}\n\n{description}\n\n"
    full = (header + body.strip() + "\n").strip() + "\n"
    if _measure(full, unit) <= limit:
        return full, False, False

    invariant_blocks, remainder_body = _extract_invariant_blocks(body)
    if invariant_blocks:
        invariants_text = "\n\n".join(invariant_blocks)
        kept_lines: list[str] = [f"# {name}", "", description, "", invariants_text]
        base = "\n".join(kept_lines).rstrip() + "\n"
        if _measure(base, unit) > limit:
            # Never slice or drop protected invariant blocks; fail budget explicitly instead.
            return base, True, True
        for line in remainder_body.splitlines():
            s = line.strip()
            if not s:
                continue
            if re.match(r"^(#{1,3}\s|\d+\.\s|-\s)", s):
                candidate = "\n".join([*kept_lines, s]) + "\n"
                if _measure(candidate, unit) <= limit:
                    kept_lines.append(s)
        result = "\n".join(kept_lines).rstrip() + "\n"
        return result, True, False

    # No invariant blocks: keep numbered rules & headings first within `limit`.
    kept_lines = [f"# {name}", "", description, ""]
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        if re.match(r"^(#{1,3}\s|\d+\.\s|-\s)", s):
            candidate = "\n".join([*kept_lines, s]) + "\n"
            if _measure(candidate, unit) <= limit:
                kept_lines.append(s)
    result = "\n".join(kept_lines).rstrip() + "\n"
    if _measure(result, unit) > limit:
        result = _truncate_to_budget(result, limit, unit)
    return result, True, False


def compile_generic_skill(
    skill_path: str | Path,
    *,
    hosts: list[str] | None = None,
    root: Path = ROOT,
    strict: bool = False,
) -> dict[str, Any]:
    """Compile any AI skill directory or SKILL.md into artifacts for the requested host slugs."""
    raw_target = Path(skill_path)
    if raw_target.is_file() and raw_target.name != "SKILL.md":
        msg = f"File target must be named SKILL.md, got: {raw_target.name!r}"
        raise ValueError(msg)
    raw_skill_md = raw_target if raw_target.is_file() else (raw_target / "SKILL.md")
    if raw_skill_md.is_symlink():
        msg = f"Refusing symlinked SKILL.md: {raw_skill_md}"
        raise ValueError(msg)

    target = raw_target.resolve()
    if target.is_file() and target.name != "SKILL.md":
        msg = f"File target must be named SKILL.md, got: {target.name!r}"
        raise ValueError(msg)
    skill_root = target.parent if target.is_file() else target
    skill_md_path = target if target.is_file() else (target / "SKILL.md")
    if not skill_md_path.is_file():
        msg = f"SKILL.md not found at {skill_md_path}"
        raise ValueError(msg)

    raw_md = normalize_lf(skill_md_path.read_text(encoding="utf-8"))
    fm = parse_frontmatter(raw_md) or {}
    raw_name = fm["name"] if "name" in fm else skill_root.name
    skill_name = _validate_skill_name(raw_name)
    raw_desc = fm.get("description")
    description = raw_desc if isinstance(raw_desc, str) and raw_desc.strip() else f"AI skill: {skill_name}"
    body = _strip_frontmatter(raw_md)
    has_invariants = bool(_extract_invariant_blocks(body)[0])

    all_hosts = load_hosts_registry(root)
    if hosts:
        wanted = set(hosts)
        known = {h["slug"] for h in all_hosts}
        unknown = sorted(wanted - known)
        if unknown:
            msg = f"Unknown host slug(s): {', '.join(unknown)}"
            raise ValueError(msg)
        selected = [h for h in all_hosts if h["slug"] in wanted]
    else:
        selected = all_hosts

    # Collect extra bundle files for Class A skill_dir hosts (DSH / Claude Code / Agent Skills)
    bundle_extras: dict[str, bytes] = {}
    if skill_root.is_dir():
        for sub in sorted(skill_root.rglob("*")):
            if _has_symlink_in_rel_path(sub, skill_root):
                continue
            resolved_sub = sub.resolve()
            if not resolved_sub.is_relative_to(skill_root):
                continue
            if not sub.is_file() or resolved_sub == skill_md_path.resolve():
                continue
            rel_parts = sub.relative_to(skill_root).parts
            if _is_sensitive_rel_parts(rel_parts):
                continue
            if sub.suffix.lower() not in ALLOWED_TEXT_EXTENSIONS:
                continue
            raw_bytes = sub.read_bytes()
            if b"\x00" in raw_bytes:
                continue
            try:
                raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                continue
            rel_posix = sub.relative_to(skill_root).as_posix()
            _validate_rel_path(rel_posix)
            bundle_extras[rel_posix] = raw_bytes

    files: dict[str, bytes] = {}
    entries: list[dict[str, Any]] = []

    for host in selected:
        slug = host["slug"]
        variant = host["variant"]
        budget = host.get("budget") or {"unit": "chars", "field": "file", "limit": 8000}
        unit = str(budget.get("unit") or "chars")
        limit = int(budget["limit"])
        trimmed = False
        guardrail_overflow = False

        if variant == "skill_dir":
            primary_rel = f"{slug}/{skill_name}/SKILL.md"
            primary_text = raw_md
            for extra_rel, extra_bytes in bundle_extras.items():
                extra_out = _validate_rel_path(f"{slug}/{skill_name}/{extra_rel}")
                files[extra_out] = extra_bytes
            used = _measure(description, unit) if budget["field"] == "description" else _measure(primary_text, unit)
            if budget["field"] != "description" and has_invariants and used > limit:
                guardrail_overflow = True
        elif variant == "cursor_mdc":
            primary_rel = f"{slug}/.cursor/rules/{skill_name}.mdc"
            desc_flat = " ".join(description.split())
            if len(desc_flat) > 500:
                desc_safe = desc_flat[:500]
                trimmed = True
            else:
                desc_safe = desc_flat
            desc_yaml = json.dumps(desc_safe, ensure_ascii=False)
            primary_text = (
                "---\n"
                f"name: {skill_name}\n"
                f"description: {desc_yaml}\n"
                'globs: ["**/*"]\n'
                "alwaysApply: true\n"
                "---\n\n"
                f"{body.strip()}\n"
            )
            used = _measure(desc_safe, unit) if budget["field"] == "description" else _measure(primary_text, unit)
            if budget["field"] != "description" and has_invariants and used > limit:
                guardrail_overflow = True
        elif variant == "claude_md":
            primary_rel = f"{slug}/CLAUDE.md"
            primary_text, trimmed, guardrail_overflow = _compact_for_chat(
                f"CLAUDE.md — {skill_name}", description, body, limit, unit=unit
            )
            used = _measure(primary_text, unit)
        elif variant == "agents_md":
            target_file = host["target"].strip().lstrip("/")
            if not target_file or target_file.endswith("/") or "*" in target_file:
                target_file = "AGENTS.md"
            _validate_rel_path(target_file)
            primary_rel = f"{slug}/{target_file}"
            primary_text, trimmed, guardrail_overflow = _compact_for_chat(
                f"{skill_name} ({host['name']})", description, body, limit, unit=unit
            )
            used = _measure(primary_text, unit)
        elif variant == "chat_prompt":
            primary_rel = f"{slug}/chat_prompt.md"
            primary_text, trimmed, guardrail_overflow = _compact_for_chat(
                skill_name, description, body, limit, unit=unit
            )
            used = _measure(primary_text, unit)
        else:  # system_prompt
            primary_rel = f"{slug}/system_prompt.md"
            primary_text, trimmed, guardrail_overflow = _compact_for_chat(
                f"System Prompt — {skill_name} ({host['name']})",
                f"Placement: {host['target']}. {description}",
                body,
                limit,
                unit=unit,
            )
            used = _measure(primary_text, unit)

        if strict and guardrail_overflow:
            msg = f"{slug}: protected guardrail invariants exceed budget ({used} > {limit} {unit})"
            raise ValueError(msg)

        _validate_rel_path(primary_rel)
        raw_out = primary_text.encode("utf-8")
        files[primary_rel] = raw_out
        entries.append(
            {
                "host": slug,
                "name": host["name"],
                "class": host["class"],
                "variant": variant,
                "target": host["target"],
                "path": primary_rel,
                "bytes": len(raw_out),
                "sha256": sha256_bytes(raw_out),
                "budget": {
                    "unit": budget["unit"],
                    "field": budget["field"],
                    "limit": limit,
                    "used": used,
                    "ok": (used <= limit) and not guardrail_overflow,
                },
                "trimmed": trimmed,
                "guardrail_overflow": guardrail_overflow,
            }
        )

    manifest = {
        "version": 1,
        "skill": skill_name,
        "description": description,
        "host_count": len(entries),
        "entries": entries,
    }
    files["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    for rel in files:
        _validate_rel_path(rel)
    return {"manifest": manifest, "files": files}


def write_skill_bundle(
    skill_path: str | Path,
    out_dir: str | Path,
    *,
    hosts: list[str] | None = None,
    make_zip: bool = True,
    strict: bool = False,
) -> dict[str, Any]:
    """Write compiled multi-host artifacts (+ optional deterministic zip & SHA256SUMS) to `out_dir`."""
    result = compile_generic_skill(skill_path, hosts=hosts, strict=strict)
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    skill_name = _validate_skill_name(result["manifest"]["skill"])

    for rel, raw in sorted(result["files"].items()):
        _validate_rel_path(rel)
        dest = out / Path(rel)
        if not dest.resolve().is_relative_to(out):
            msg = f"Refusing to write artifact outside out_dir: {rel!r}"
            raise ValueError(msg)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)

    zip_path: Path | None = None
    sums_path: Path | None = None
    if make_zip:
        zip_path = out / f"{skill_name}-multi-host.zip"
        if not zip_path.resolve().is_relative_to(out):
            msg = f"Refusing to write zip outside out_dir: {zip_path}"
            raise ValueError(msg)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel, raw in sorted(result["files"].items()):
                _validate_rel_path(rel)
                if not (out / Path(rel)).resolve().is_relative_to(out):
                    msg = f"Refusing to zip artifact outside out_dir: {rel!r}"
                    raise ValueError(msg)
                member_path = Path(skill_name) / Path(rel)
                if member_path.is_absolute() or ".." in member_path.parts:
                    msg = f"Refusing unsafe zip member path: {member_path}"
                    raise ValueError(msg)
                info = zipfile.ZipInfo(filename=member_path.as_posix(), date_time=ZIP_FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                zf.writestr(info, raw)
        zip_sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        man_sha = hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest()
        sums_path = out / "SHA256SUMS"
        if not sums_path.resolve().is_relative_to(out):
            msg = f"Refusing to write SHA256SUMS outside out_dir: {sums_path}"
            raise ValueError(msg)
        sums_path.write_text(
            f"{zip_sha}  {zip_path.name}\n{man_sha}  manifest.json\n",
            encoding="utf-8",
            newline="\n",
        )

    return {
        "out_dir": str(out),
        "manifest": result["manifest"],
        "zip_path": str(zip_path) if zip_path else None,
        "sha256sums": str(sums_path) if sums_path else None,
    }
