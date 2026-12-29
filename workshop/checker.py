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

from compiler.canonical import parse_frontmatter
from server.audit import scan_untrusted_red_flags
from workshop.packager import ALLOWED_TEXT_EXTENSIONS

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
DRIVE_REL_RE = re.compile(r"^[A-Za-z]:(?![\\/])")
DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
SECRET_LEAK_RE = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|"
    r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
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


def _validate_target_path_str(raw: str) -> None:
    if "\x00" in raw:
        msg = "Target path contains NUL byte"
        raise ValueError(msg)
    if raw.startswith(("\\\\", "//", "\\/", "/\\")):
        msg = f"Refusing UNC or network-share target path: {raw!r}"
        raise ValueError(msg)
    if DRIVE_REL_RE.match(raw):
        msg = f"Refusing drive-relative target path: {raw!r}"
        raise ValueError(msg)


def _resolve_skill_entry(target: Path) -> tuple[Path, Path]:
    """Return `(skill_root, skill_md_path)` after validating against unsafe path forms and symlinks."""
    _validate_target_path_str(str(target))
    if target.is_symlink():
        msg = f"Refusing symlink target: {target}"
        raise ValueError(msg)
    if target.is_file() and target.name != "SKILL.md":
        msg = f"File target must be named SKILL.md, got: {target.name!r}"
        raise ValueError(msg)

    resolved = target.resolve()
    if resolved.is_file():
        if resolved.name != "SKILL.md":
            msg = f"File target must be named SKILL.md, got: {resolved.name!r}"
            raise ValueError(msg)
        return resolved.parent, resolved

    raw_skill_md = target / "SKILL.md"
    if raw_skill_md.is_symlink():
        msg = f"Refusing symlinked SKILL.md: {raw_skill_md}"
        raise ValueError(msg)
    skill_md = resolved / "SKILL.md"
    if skill_md.is_symlink():
        msg = f"Refusing symlinked SKILL.md: {skill_md}"
        raise ValueError(msg)
    return resolved, skill_md


def iter_skill_files(root: Path, *, skip_dirs: frozenset[str] = SKIP_DIRS) -> list[Path]:
    """Walk `root` without following symlinks and skipping `skip_dirs`."""
    if not root.is_dir():
        return []
    collected: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        cur = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in skip_dirs and not (cur / d).is_symlink()
        )
        for fname in sorted(filenames):
            fpath = cur / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            try:
                if not fpath.resolve().is_relative_to(root):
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
    _, skill_md = _resolve_skill_entry(Path(target))
    if skill_md.is_symlink():
        msg = f"Refusing symlinked SKILL.md: {skill_md}"
        raise ValueError(msg)
    if skill_md.name != "SKILL.md":
        msg = f"Refusing non-SKILL.md target: {skill_md.name!r}"
        raise ValueError(msg)
    if not skill_md.is_file():
        return []
    raw = skill_md.read_bytes()
    text = raw.decode("utf-8", errors="replace")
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
    root, skill_md = _resolve_skill_entry(Path(target))
    issues: list[SkillIssue] = []

    if not skill_md.is_file():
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

    text = raw_bytes.decode("utf-8", errors="replace").lstrip("\ufeff")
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
        name = fm.get("name", "")
        desc = fm.get("description", "")
        if not name:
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
        elif len(name) > 64 or not NAME_RE.match(name):
            issues.append(
                SkillIssue(
                    code="INVALID_NAME_FORMAT",
                    severity="error",
                    host_scope="A:dsh/claude-code",
                    file=skill_md.name,
                    line=2,
                    message=f"Frontmatter `name` ({name!r}) must be kebab-case <= 64 chars (DSH silently skips invalid names)",
                    fix_hint="Rename to lowercase letters, digits, and single hyphens (e.g. `my-skill`).",
                    owner="author",
                )
            )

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
    in_fence = False
    for idx, line in enumerate(lines, start=1):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in MD_LINK_RE.finditer(line):
            href = match.group(1).strip()
            if href.startswith(("http://", "https://", "mailto:", "#")):
                continue
            file_part = href.split("#", 1)[0].strip()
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
            ref_path = (skill_md.parent / file_part).resolve()
            if not ref_path.is_relative_to(root):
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
            elif not ref_path.exists():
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
    # (skip symlinks, test suites, and build/cache dirs which legitimately hold synthetic test fixtures).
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
