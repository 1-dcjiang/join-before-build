"""Structured multi-host AI skill linter with strict mode, auto-fix, and AI-fix brief.

Inspired by neko-plugin-workshop's check/fix loop, generalized across 54+ AI hosts:
  - DSH / Claude Code / Agent Skills: frontmatter `name` (kebab-case <= 64),
    `description` (<= 500 chars catalog limit), single-level discovery layout.
  - Cursor / Codex / Copilot / ChatGPT / Gemini / Dify: relative links, UTF-8/LF hygiene,
    hardcoded secret scan, prompt-injection scan, and per-host budget fit.
  - Strict mode (`strict=True`): any warning promotes to failure so nothing ships with warnings.
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from compiler.canonical import parse_frontmatter
from server.audit import scan_untrusted_red_flags
from workshop.packager import ALLOWED_TEXT_EXTENSIONS

NAME_RE = re.compile(r"\A[a-z0-9]+(?:-[a-z0-9]+)*\Z")
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
DRIVE_REL_RE = re.compile(r"^[A-Za-z]:(?![\\/])")
DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
URI_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
SECRET_LEAK_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_-])(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-(?:(?:proj|ant|live|test|svcacct)-[A-Za-z0-9_-]{20,}|[A-Za-z0-9]{20,})|"
    r"AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?i:(?:api[_-]?key|secret|token|password)['\"]?\s*[:=]\s*['\"][A-Za-z0-9._-]{12,}['\"]))"
)
RISKY_SHELL_RE = re.compile(
    r"(?i)(\brm\s+-rf\s+/|\bcurl\b[^|\n]*\|\s*(?:ba)?sh|\bwget\b[^|\n]*\|\s*(?:ba)?sh|"
    r"\bInvoke-Expression\b|\biex\s*\(|\|\s*iex\b|\bshell\s*=\s*True\b|\bos\.system\s*\()"
)
SKIP_DIRS = frozenset({".git", "__pycache__", "dist", "tests", "node_modules", ".venv"})


@dataclass(frozen=True)
class SkillIssue:
    code: str
    severity: str  # "error" | "warning"
    host_scope: str
    file: str
    line: int
    message: str
    fix_hint: str
    owner: str  # "author" | "host" | "env"
    auto_fixable: bool = False


def _is_symlink_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if isjunction is not None:
        try:
            if isjunction(path):
                return True
        except OSError:
            return True
    return False


def _exact_entry_exists(directory: Path, filename: str) -> bool:
    try:
        return filename in os.listdir(directory)
    except OSError:
        return False


def _is_exact_skill_md(skill_md: Path) -> bool:
    """Return True only when `skill_md` is a regular file with exact on-disk name 'SKILL.md'."""
    if _is_symlink_or_junction(skill_md) or not skill_md.is_file():
        return False
    return skill_md.name == "SKILL.md" and _exact_entry_exists(skill_md.parent, "SKILL.md")


def _strip_inline_code(line: str) -> str:
    """Remove CommonMark inline code spans from a single line."""
    out: list[str] = []
    i = 0
    n = len(line)
    while i < n:
        if line[i] != "`":
            out.append(line[i])
            i += 1
            continue
        j = i
        while j < n and line[j] == "`":
            j += 1
        tick_len = j - i
        k = j
        matched_end = -1
        while k < n:
            if line[k] == "`":
                m = k
                while m < n and line[m] == "`":
                    m += 1
                if m - k == tick_len:
                    matched_end = m
                    break
                k = m
            else:
                k += 1
        if matched_end != -1:
            i = matched_end
        else:
            out.append(line[i:j])
            i = j
    return "".join(out)


def _validate_target_path_str(raw: str) -> None:
    if not raw or not raw.strip():
        msg = "Target path must be a non-empty path"
        raise ValueError(msg)
    if "\x00" in raw:
        msg = "Target path contains NUL byte"
        raise ValueError(msg)
    if raw.startswith(("\\\\", "//", "\\/", "/\\")):
        msg = f"Refusing UNC or network-share target path: {raw!r}"
        raise ValueError(msg)
    if DRIVE_REL_RE.match(raw):
        msg = f"Refusing drive-relative target path: {raw!r}"
        raise ValueError(msg)


def _resolve_skill_entry(target: str | Path) -> tuple[Path, Path]:
    """Return `(skill_root, skill_md_path)` after validating against unsafe path forms and symlinks."""
    raw_str = target if isinstance(target, str) else str(target)
    _validate_target_path_str(raw_str)
    target_path = target if isinstance(target, Path) else Path(target)
    if _is_symlink_or_junction(target_path):
        msg = f"Refusing symlink/junction target: {target_path}"
        raise ValueError(msg)
    if target_path.is_file() and target_path.name != "SKILL.md":
        msg = f"File target must be named SKILL.md, got: {target_path.name!r}"
        raise ValueError(msg)

    resolved = target_path.resolve()
    if resolved.is_file():
        if resolved.name != "SKILL.md" or not _exact_entry_exists(resolved.parent, "SKILL.md"):
            msg = f"File target must be named SKILL.md (exact case), got: {resolved.name!r}"
            raise ValueError(msg)
        return resolved.parent, resolved

    raw_skill_md = target_path / "SKILL.md"
    if _is_symlink_or_junction(raw_skill_md):
        msg = f"Refusing symlinked SKILL.md: {raw_skill_md}"
        raise ValueError(msg)
    skill_md = resolved / "SKILL.md"
    if _is_symlink_or_junction(skill_md):
        msg = f"Refusing symlinked SKILL.md: {skill_md}"
        raise ValueError(msg)
    return resolved, skill_md


def iter_skill_files(root: Path, *, skip_dirs: frozenset[str] = SKIP_DIRS) -> list[Path]:
    """Walk `root` without following symlinks/junctions and skipping `skip_dirs`."""
    try:
        resolved_root = root.resolve()
    except OSError:
        return []
    if not resolved_root.is_dir():
        return []
    collected: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(resolved_root, topdown=True, followlinks=False):
        cur = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in skip_dirs:
                continue
            dpath = cur / d
            if _is_symlink_or_junction(dpath):
                continue
            try:
                if not dpath.resolve().is_relative_to(resolved_root):
                    continue
            except OSError:
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs
        for fname in sorted(filenames):
            fpath = cur / fname
            if _is_symlink_or_junction(fpath) or not fpath.is_file():
                continue
            try:
                if not fpath.resolve().is_relative_to(resolved_root):
                    continue
            except OSError:
                continue
            collected.append(fpath)
    return collected


def _redact_path(path_text: str) -> str:
    home = os.path.expanduser("~")
    if home:
        return path_text.replace(home, "<HOME>")
    return path_text


def auto_fix_skill(target: str | Path) -> list[str]:
    """Apply safe deterministic hygiene fixes (UTF-8 BOM, CRLF->LF, trailing whitespace, trailing newline)."""
    _, skill_md = _resolve_skill_entry(target)
    if _is_symlink_or_junction(skill_md):
        msg = f"Refusing symlinked SKILL.md: {skill_md}"
        raise ValueError(msg)
    if skill_md.name != "SKILL.md":
        msg = f"Refusing non-SKILL.md target: {skill_md.name!r}"
        raise ValueError(msg)
    if not _is_exact_skill_md(skill_md):
        return []
    raw = skill_md.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        msg = f"Cannot auto-fix non-UTF-8 SKILL.md ({exc.reason} at byte {exc.start}); re-save as UTF-8 first"
        raise ValueError(msg) from exc
    has_bom = text.startswith("\ufeff")
    if has_bom:
        text = text.lstrip("\ufeff")
    fixed_lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    fixed = "\n".join(fixed_lines).rstrip("\n") + "\n"
    actions: list[str] = []
    if has_bom:
        actions.append("removed UTF-8 BOM")
    if b"\r\n" in raw:
        actions.append("normalized CRLF to LF")
    elif b"\r" in raw:
        actions.append("normalized CR to LF")
    if fixed.encode("utf-8") != raw:
        skill_md.write_text(fixed, encoding="utf-8", newline="\n")
        if not actions:
            actions.append("trimmed trailing whitespace and ensured final newline")
    return actions


def check_skill(
    target: str | Path,
    *,
    strict: bool = False,
    target_hosts: list[str] | None = None,
) -> dict[str, Any]:
    """Run structured multi-host verification on a skill directory or SKILL.md file."""
    root, skill_md = _resolve_skill_entry(target)
    issues: list[SkillIssue] = []

    if not _is_exact_skill_md(skill_md):
        issues.append(
            SkillIssue(
                code="MISSING_SKILL_MD",
                severity="error",
                host_scope="all",
                file="SKILL.md",
                line=1,
                message="SKILL.md not found in skill directory",
                fix_hint="Create SKILL.md at the top level of the skill directory (DSH/Agent Skills discover only 1 level deep).",
                owner="author",
            )
        )
        return _finalize_report(root, issues, strict=strict, target_hosts=target_hosts)

    raw_bytes = skill_md.read_bytes()
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        issues.append(
            SkillIssue(
                code="UTF8_BOM",
                severity="warning",
                host_scope="all",
                file=skill_md.name,
                line=1,
                message="SKILL.md starts with a UTF-8 BOM (EF BB BF)",
                fix_hint="Run `python -m workshop.cli check <dir> --fix` to remove the UTF-8 BOM.",
                owner="author",
                auto_fixable=True,
            )
        )
    if b"\r\n" in raw_bytes:
        issues.append(
            SkillIssue(
                code="CRLF_LINE_ENDINGS",
                severity="warning",
                host_scope="all",
                file=skill_md.name,
                line=1,
                message="SKILL.md uses CRLF line endings instead of LF",
                fix_hint="Run `python -m workshop.cli check <dir> --fix` to normalize to LF.",
                owner="author",
                auto_fixable=True,
            )
        )

    try:
        text = raw_bytes.decode("utf-8").lstrip("\ufeff")
    except UnicodeDecodeError as exc:
        issues.append(
            SkillIssue(
                code="INVALID_UTF8",
                severity="error",
                host_scope="all",
                file=skill_md.name,
                line=1,
                message=f"SKILL.md is not valid UTF-8 ({exc.reason} at byte {exc.start})",
                fix_hint="Re-save SKILL.md as valid UTF-8 (without BOM).",
                owner="author",
                auto_fixable=False,
            )
        )
        return _finalize_report(root, issues, strict=strict, target_hosts=target_hosts)

    lines = text.splitlines()
    fm = parse_frontmatter(text)

    if fm is None:
        issues.append(
            SkillIssue(
                code="MISSING_FRONTMATTER",
                severity="error",
                host_scope="A:dsh/claude-code/agent-skills",
                file=skill_md.name,
                line=1,
                message="SKILL.md is missing YAML frontmatter (`--- ... ---`)",
                fix_hint="Add frontmatter with `name` (kebab-case) and `description` (<= 500 chars).",
                owner="author",
            )
        )
    else:
        raw_name = fm.get("name")
        if raw_name is None or (isinstance(raw_name, str) and not raw_name.strip()):
            issues.append(
                SkillIssue(
                    code="MISSING_NAME",
                    severity="error",
                    host_scope="A:dsh/claude-code",
                    file=skill_md.name,
                    line=2,
                    message="Frontmatter missing required `name` field",
                    fix_hint="Set `name: my-skill-name` in kebab-case (1..64 chars).",
                    owner="author",
                )
            )
        elif not isinstance(raw_name, str):
            issues.append(
                SkillIssue(
                    code="INVALID_NAME_FORMAT",
                    severity="error",
                    host_scope="A:dsh/claude-code",
                    file=skill_md.name,
                    line=2,
                    message=f"Frontmatter `name` must be a string, got {type(raw_name).__name__} ({raw_name!r})",
                    fix_hint="Set `name: my-skill-name` as a plain kebab-case string (1..64 chars).",
                    owner="author",
                )
            )
        else:
            name = raw_name.strip()
            if name != raw_name or len(name) > 64 or not NAME_RE.match(name):
                issues.append(
                    SkillIssue(
                        code="INVALID_NAME_FORMAT",
                        severity="error",
                        host_scope="A:dsh/claude-code",
                        file=skill_md.name,
                        line=2,
                        message=f"Frontmatter `name` ({raw_name!r}) must be kebab-case <= 64 chars (DSH silently skips invalid names)",
                        fix_hint="Rename to lowercase letters, digits, and single hyphens (e.g. `my-skill`).",
                        owner="author",
                    )
                )

        raw_desc = fm.get("description")
        if raw_desc is None:
            issues.append(
                SkillIssue(
                    code="MISSING_DESCRIPTION",
                    severity="error",
                    host_scope="A:dsh/claude-code/cursor",
                    file=skill_md.name,
                    line=3,
                    message="Frontmatter missing required `description` field",
                    fix_hint="Add trigger-rich `description` within 500 characters.",
                    owner="author",
                )
            )
        elif not isinstance(raw_desc, str):
            issues.append(
                SkillIssue(
                    code="INVALID_DESCRIPTION",
                    severity="error",
                    host_scope="A:dsh/claude-code/cursor",
                    file=skill_md.name,
                    line=3,
                    message=f"Frontmatter `description` must be a string, got {type(raw_desc).__name__}",
                    fix_hint="Set `description` to a trigger-rich plain string within 500 characters.",
                    owner="author",
                )
            )
        else:
            desc = raw_desc.strip()
            if not desc:
                issues.append(
                    SkillIssue(
                        code="MISSING_DESCRIPTION",
                        severity="error",
                        host_scope="A:dsh/claude-code/cursor",
                        file=skill_md.name,
                        line=3,
                        message="Frontmatter missing required `description` field",
                        fix_hint="Add trigger-rich `description` within 500 characters.",
                        owner="author",
                    )
                )
            elif len(desc) > 1024:
                issues.append(
                    SkillIssue(
                        code="DESCRIPTION_OVER_SPEC_LIMIT",
                        severity="error",
                        host_scope="A:agent-skills",
                        file=skill_md.name,
                        line=3,
                        message=f"`description` is {len(desc)} chars (> 1024 hard limit)",
                        fix_hint="Compress `description` to <= 500 chars with primary triggers first.",
                        owner="author",
                    )
                )
            elif len(desc) > 500:
                issues.append(
                    SkillIssue(
                        code="DESCRIPTION_OVER_DSH_LIMIT",
                        severity="warning",
                        host_scope="A:deepseek-harness/cursor",
                        file=skill_md.name,
                        line=3,
                        message=f"`description` is {len(desc)} chars (> 500 DSH catalog truncation limit)",
                        fix_hint="Keep `description` <= 500 chars so DSH/Cursor do not truncate trigger words.",
                        owner="author",
                    )
                )

        if not str(fm.get("license") or "").strip():
            issues.append(
                SkillIssue(
                    code="MISSING_LICENSE_FIELD",
                    severity="warning",
                    host_scope="all",
                    file=skill_md.name,
                    line=2,
                    message="Frontmatter has no `license` field",
                    fix_hint="Add `license: MIT` (or actual SPDX identifier) to frontmatter.",
                    owner="author",
                )
            )

    # Check relative links inside SKILL.md
    fence_char: str | None = None
    fence_len = 0
    for idx, line in enumerate(lines, start=1):
        if fence_char is not None:
            stripped = line.strip()
            if len(stripped) >= fence_len and all(ch == fence_char for ch in stripped):
                fence_char = None
                fence_len = 0
            continue
        m_fence = FENCE_OPEN_RE.match(line)
        if m_fence:
            marker, rest = m_fence.group(1), m_fence.group(2)
            # Backtick code fence info strings cannot contain backticks (ignores single-line ```...```)
            if marker[0] == "~" or "`" not in rest:
                fence_char = marker[0]
                fence_len = len(marker)
                continue
        cleaned_line = _strip_inline_code(line)
        for match in MD_LINK_RE.finditer(cleaned_line):
            href = match.group(1).strip()
            if not href or href.startswith("#"):
                continue
            if not DRIVE_PREFIX_RE.match(href) and URI_SCHEME_RE.match(href):
                continue
            raw_part = re.split(r"[#?]", href, maxsplit=1)[0].strip()
            file_part = unquote(raw_part).strip()
            if not file_part:
                continue
            if (
                "\x00" in file_part
                or file_part.startswith(("/", "\\", "//", "\\\\", "\\/", "/\\"))
                or DRIVE_PREFIX_RE.match(file_part)
                or Path(file_part).is_absolute()
            ):
                issues.append(
                    SkillIssue(
                        code="BROKEN_RELATIVE_LINK",
                        severity="error",
                        host_scope="A:skill_dir",
                        file=skill_md.name,
                        line=idx,
                        message=f"Unsafe or non-relative link (must stay inside skill directory): {href}",
                        fix_hint=f"Replace `{href}` with a relative path inside the skill directory.",
                        owner="author",
                    )
                )
                continue
            try:
                ref_path = (skill_md.parent / file_part).resolve()
                in_root = ref_path.is_relative_to(root)
                exists = ref_path.exists() if in_root else False
            except OSError:
                issues.append(
                    SkillIssue(
                        code="BROKEN_RELATIVE_LINK",
                        severity="error",
                        host_scope="A:skill_dir",
                        file=skill_md.name,
                        line=idx,
                        message=f"Invalid or unresolvable relative link: {href}",
                        fix_hint=f"Replace `{href}` with a valid relative path inside the skill directory.",
                        owner="author",
                    )
                )
                continue
            if not in_root:
                issues.append(
                    SkillIssue(
                        code="BROKEN_RELATIVE_LINK",
                        severity="error",
                        host_scope="A:skill_dir",
                        file=skill_md.name,
                        line=idx,
                        message=f"Relative link escapes skill root: {href}",
                        fix_hint=f"Keep `{href}` inside the skill directory.",
                        owner="author",
                    )
                )
            elif not exists:
                issues.append(
                    SkillIssue(
                        code="BROKEN_RELATIVE_LINK",
                        severity="error",
                        host_scope="A:skill_dir",
                        file=skill_md.name,
                        line=idx,
                        message=f"Broken relative link: {href}",
                        fix_hint=f"Create `{file_part}` or fix the markdown link path.",
                        owner="author",
                    )
                )

    # Check secrets, risky shell commands, and prompt-injection patterns across shipped skill files
    # (skip symlinks, test suites, and build/cache dirs; packager also excludes tests/ so unscanned tests never ship).
    walked_files = iter_skill_files(root)
    scan_files = [skill_md]
    for sub in walked_files:
        if sub.resolve() == skill_md.resolve():
            continue
        if sub.suffix.lower() in ALLOWED_TEXT_EXTENSIONS:
            scan_files.append(sub)

    for path in scan_files:
        rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
        content = path.read_text(encoding="utf-8", errors="replace")
        for idx, line in enumerate(content.splitlines(), start=1):
            if SECRET_LEAK_RE.search(line):
                issues.append(
                    SkillIssue(
                        code="HARDCODED_SECRET",
                        severity="error",
                        host_scope="security",
                        file=rel,
                        line=idx,
                        message="Possible hardcoded API key / token detected",
                        fix_hint="Remove credential from skill files and read from environment variables only.",
                        owner="author",
                    )
                )
            if RISKY_SHELL_RE.search(line):
                issues.append(
                    SkillIssue(
                        code="RISKY_SHELL_COMMAND",
                        severity="warning",
                        host_scope="security",
                        file=rel,
                        line=idx,
                        message="Destructive or remote-pipe shell command detected",
                        fix_hint="Avoid piping remote URLs into a shell or destructive commands; require human confirmation.",
                        owner="author",
                    )
                )
        for rf in scan_untrusted_red_flags(content, source=rel):
            if rf["kind"] == "prompt_injection":
                issues.append(
                    SkillIssue(
                        code="PROMPT_INJECTION_PHRASE",
                        severity="warning",
                        host_scope="security",
                        file=rel,
                        line=int(rf["source"].split(":")[-1]),
                        message=f"Prompt-injection-like phrase found: {rf['excerpt']}",
                        fix_hint="Quote untrusted examples inside explicit data/documentation context.",
                        owner="author",
                    )
                )

    # Check DSH single-level nested SKILL.md trap (skipping symlinks & SKIP_DIRS)
    if root.is_dir():
        nested_skills = [
            p.relative_to(root).as_posix()
            for p in walked_files
            if p.name == "SKILL.md" and p.resolve() != skill_md.resolve()
        ]
        if nested_skills:
            issues.append(
                SkillIssue(
                    code="NESTED_SKILL_MD",
                    severity="warning",
                    host_scope="A:deepseek-harness",
                    file=nested_skills[0],
                    line=1,
                    message=f"Nested SKILL.md found ({', '.join(nested_skills[:3])}); DSH only discovers 1 level deep",
                    fix_hint="Flatten nested skills into separate top-level skill directories.",
                    owner="author",
                )
            )

    return _finalize_report(root, issues, strict=strict, target_hosts=target_hosts)


def build_ai_fix_brief(report: dict[str, Any]) -> str:
    """Sanitized, copy-pasteable AI repair prompt (inspired by neko-plugin-workshop)."""
    issues = report.get("issues") or []
    if not issues:
        return "No issues to fix — skill passed all checks."
    lines = [
        "Please fix the following structured skill verification issues without weakening core rules:",
        f"- Skill directory: {_redact_path(str(report.get('skill_dir', '<skill>')))}",
        f"- Strict mode: {report.get('strict', False)}",
        f"- Summary: {report.get('error_count', 0)} error(s), {report.get('warning_count', 0)} warning(s)",
        "",
        "Issues:",
    ]
    for iss in issues:
        lines.append(
            f"- [{iss['severity'].upper()} {iss['code']}] {iss['file']}:{iss['line']} "
            f"(host={iss['host_scope']}, owner={iss['owner']}): {iss['message']} "
            f"-> Fix: {iss['fix_hint']}"
        )
    return "\n".join(lines)


def _finalize_report(
    root: Path,
    issues: list[SkillIssue],
    *,
    strict: bool,
    target_hosts: list[str] | None,
) -> dict[str, Any]:
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    ok = (len(errors) == 0 and len(warnings) == 0) if strict else (len(errors) == 0)
    report: dict[str, Any] = {
        "ok": ok,
        "strict": strict,
        "skill_dir": str(root),
        "target_hosts": target_hosts or ["all"],
        "error_count": len(errors),
        "warning_count": len(warnings),
        "issues": [asdict(i) for i in issues],
    }
    report["ai_fix_brief"] = build_ai_fix_brief(report)
    return report
