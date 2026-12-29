"""7-Step Dry-Run Verification Sandbox for universal AI skills.

Inspired by neko-plugin-workshop's 7-step sandbox:
  1. env_check           — Python version & UTF-8 readiness
  2. layout_check        — top-level SKILL.md & single-level DSH/Agent Skills layout
  3. frontmatter_budget  — structured checker across DSH/Claude/Cursor/ChatGPT constraints
  4. safety_scan         — secrets, prompt-injection, risky shell/network/fs triggers (`needs_confirm`)
  5. dry_compile         — compile to representative A/B/C/D hosts in an in-memory sandbox
  6. artifact_verify     — verify every compiled artifact's UTF-8, non-empty bytes, and sha256
  7. script_smoke        — AST-parse bundled Python scripts (never executes untrusted code on host)

Returns step-by-step progress, owner diagnosis (`谁能修`), and sanitized AI-fix/repro packet.
"""

from __future__ import annotations

import ast
import hashlib
import re
import sys
from pathlib import Path
from typing import Any

from workshop.checker import (
    _is_exact_skill_md,
    _redact_path,
    _resolve_skill_entry,
    build_ai_fix_brief,
    check_skill,
    iter_skill_files,
)
from workshop.packager import compile_generic_skill

DEFAULT_SANDBOX_HOSTS = ["deepseek-harness", "claude-code", "codex", "cursor", "chatgpt", "dify"]
CAPABILITY_SCAN_EXTENSIONS = frozenset({".py", ".js", ".ts", ".sh", ".ps1"})
_TEST_DIR_NAMES = frozenset({"test", "tests", "__tests__"})

CAPABILITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "network_access",
        re.compile(
            r"(?:^\s*(?:import|from)\s+(?:urllib|requests|httpx|aiohttp)\b"
            r"|\b(?:urllib|requests|httpx|aiohttp)\.[A-Za-z_]\w*"
            r"|\bfetch\s*\("
            r"|(?:^\s*(?:(?:if|then|elif|else|do)\s+)?|[;&|(`]\s*)(?:curl|wget)\s+(?:-|[A-Za-z][A-Za-z0-9+.-]*://|\$|['\"]))",
            re.MULTILINE,
        ),
    ),
    (
        "subprocess_exec",
        re.compile(
            r"(?:^\s*(?:import|from)\s+subprocess\b"
            r"|\b(?:subprocess\.[A-Za-z_]\w*|(?:os\.system|os\.popen|Popen|execFile|spawn)\s*\())",
            re.MULTILINE,
        ),
    ),
    (
        "filesystem_write",
        re.compile(r"\b(?:write_text|write_bytes|shutil\.rmtree|os\.remove|os\.unlink|unlink)\s*\("),
    ),
]


def _is_test_script(script_path: Path, skill_root: Path) -> bool:
    try:
        rel_parts = script_path.relative_to(skill_root).parts
    except ValueError:
        rel_parts = script_path.parts
    if any(part.lower() in _TEST_DIR_NAMES for part in rel_parts[:-1]):
        return True
    fname = script_path.name.lower()
    if fname.startswith("test_") and fname.endswith(".py"):
        return True
    if fname.endswith("_test.py"):
        return True
    return False


def _strip_comment_lines(src: str, suffix: str) -> str:
    prefix = "//" if suffix in {".js", ".ts"} else "#"
    return "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith(prefix))


def run_sandbox(
    target: str | Path,
    *,
    strict: bool = False,
    hosts: list[str] | None = None,
) -> dict[str, Any]:
    """Run the 7-step dry-run verification pipeline without executing untrusted scripts."""
    skill_root, skill_md = _resolve_skill_entry(target)
    target_hosts = hosts or list(DEFAULT_SANDBOX_HOSTS)
    steps: list[dict[str, Any]] = []

    # Step 1: env_check
    py_ver = ".".join(map(str, sys.version_info[:3]))
    env_ok = sys.version_info >= (3, 10)
    steps.append(
        {
            "step": 1,
            "id": "env_check",
            "label": "环境检查",
            "status": "pass" if env_ok else "fail",
            "owner": "env",
            "detail": f"Python {py_ver}, encoding={sys.getdefaultencoding()}",
        }
    )

    # Step 2: layout_check
    has_skill_md = _is_exact_skill_md(skill_md)
    walked_files = iter_skill_files(skill_root)
    nested = [
        p.relative_to(skill_root).as_posix()
        for p in walked_files
        if p.name == "SKILL.md" and p.resolve() != skill_md.resolve()
    ]
    layout_status = "fail" if not has_skill_md else ("warn" if nested else "pass")
    steps.append(
        {
            "step": 2,
            "id": "layout_check",
            "label": "目录与单层发现检查",
            "status": layout_status,
            "owner": "author",
            "detail": (
                "SKILL.md missing"
                if not has_skill_md
                else (f"nested SKILL.md found: {', '.join(nested[:3])}" if nested else "top-level SKILL.md present")
            ),
        }
    )

    # Step 3: frontmatter_budget (via structured checker)
    check_report = check_skill(target, strict=strict, target_hosts=target_hosts)
    fm_status = "pass" if check_report["ok"] else "fail"
    steps.append(
        {
            "step": 3,
            "id": "frontmatter_budget",
            "label": "Frontmatter 与宿主预算校验",
            "status": fm_status,
            "owner": "author",
            "detail": f"{check_report['error_count']} error(s), {check_report['warning_count']} warning(s) (strict={strict})",
        }
    )

    # Step 4: safety_scan (hardcoded secrets, risky commands, capability confirmation flags)
    capabilities: list[str] = []
    for script_path in walked_files:
        suffix = script_path.suffix.lower()
        if suffix not in CAPABILITY_SCAN_EXTENSIONS:
            continue
        if _is_test_script(script_path, skill_root):
            continue
        src = _strip_comment_lines(script_path.read_text(encoding="utf-8", errors="replace"), suffix)
        for cap_name, rx in CAPABILITY_PATTERNS:
            if rx.search(src) and cap_name not in capabilities:
                capabilities.append(cap_name)
    sec_errors = [i for i in check_report["issues"] if i["code"] == "HARDCODED_SECRET"]
    sec_warns = [i for i in check_report["issues"] if i["code"] in {"RISKY_SHELL_COMMAND", "PROMPT_INJECTION_PHRASE"}]
    if sec_errors:
        safety_status = "fail"
    elif sec_warns or capabilities:
        safety_status = "needs_confirm"
    else:
        safety_status = "pass"
    steps.append(
        {
            "step": 4,
            "id": "safety_scan",
            "label": "试运行保护与安全扫描",
            "status": safety_status,
            "owner": "author",
            "detail": (
                f"secrets={len(sec_errors)}, warnings={len(sec_warns)}, "
                f"script_capabilities={capabilities or ['none']}"
            ),
            "capabilities_requiring_confirmation": capabilities,
        }
    )

    # Step 5: dry_compile
    compiled: dict[str, Any] | None = None
    compile_err = ""
    if has_skill_md:
        try:
            compiled = compile_generic_skill(target, hosts=target_hosts)
        except (ValueError, OSError) as exc:
            compile_err = str(exc)
    steps.append(
        {
            "step": 5,
            "id": "dry_compile",
            "label": "内存沙箱试编译",
            "status": "pass" if compiled is not None else "fail",
            "owner": "author",
            "detail": (
                f"compiled {compiled['manifest']['host_count']} target hosts ({len(compiled['files'])} files)"
                if compiled is not None
                else (compile_err or "skipped because SKILL.md is missing")
            ),
        }
    )

    # Step 6: artifact_verify
    over_budget: list[str] = []
    guardrail_overflows: list[str] = []
    integrity_errors: list[str] = []
    if compiled is not None:
        compiled_files = compiled.get("files") or {}
        for entry in compiled["manifest"]["entries"]:
            if not entry["budget"]["ok"]:
                over_budget.append(f"{entry['host']}({entry['budget']['used']}>{entry['budget']['limit']})")
            if entry.get("guardrail_overflow"):
                guardrail_overflows.append(
                    f"{entry['host']}({entry['budget']['used']}>{entry['budget']['limit']})"
                )
            rel_path = entry["path"]
            raw = compiled_files.get(rel_path)
            if not isinstance(raw, (bytes, bytearray)) or len(raw) == 0:
                integrity_errors.append(f"{rel_path}: missing or empty bytes")
                continue
            try:
                bytes(raw).decode("utf-8")
            except UnicodeDecodeError:
                integrity_errors.append(f"{rel_path}: invalid UTF-8")
                continue
            if hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
                integrity_errors.append(f"{rel_path}: sha256 mismatch")
    art_status = "fail" if (compiled is None or over_budget or guardrail_overflows or integrity_errors) else "pass"
    art_failures: list[str] = []
    if over_budget:
        art_failures.append(f"over budget: {', '.join(over_budget)}")
    if guardrail_overflows:
        art_failures.append(f"guardrail overflow: {', '.join(guardrail_overflows)}")
    if integrity_errors:
        art_failures.append(f"integrity errors: {', '.join(integrity_errors)}")
    steps.append(
        {
            "step": 6,
            "id": "artifact_verify",
            "label": "产物完整性与预算核验",
            "status": art_status,
            "owner": "author",
            "detail": (
                "all compiled artifacts within budget & sha256 verified"
                if art_status == "pass"
                else ("; ".join(art_failures) if art_failures else "no compiled artifacts")
            ),
        }
    )

    # Step 7: script_smoke (syntax AST parse only — never execute third-party code on host!)
    py_files = [p for p in walked_files if p.suffix.lower() == ".py"]
    syntax_errors: list[str] = []
    for py in py_files:
        try:
            ast.parse(py.read_bytes(), filename=str(py))
        except SyntaxError as exc:
            syntax_errors.append(f"{py.relative_to(skill_root).as_posix()}:{exc.lineno}: {exc.msg}")
        except (ValueError, RecursionError, OSError) as exc:
            syntax_errors.append(f"{py.relative_to(skill_root).as_posix()}: {exc}")
    steps.append(
        {
            "step": 7,
            "id": "script_smoke",
            "label": "静态语法检查（AST 解析，不执行第三方代码）",
            "status": "fail" if syntax_errors else "pass",
            "owner": "author",
            "detail": (
                f"syntax errors: {'; '.join(syntax_errors)}"
                if syntax_errors
                else f"parsed {len(py_files)} Python script(s) cleanly"
            ),
        }
    )

    failed_steps = [s for s in steps if s["status"] == "fail"]
    warn_steps = [s for s in steps if s["status"] == "warn"]
    ok = (not failed_steps and not warn_steps) if strict else (not failed_steps)

    non_step3_failures = [
        s for s in (failed_steps + (warn_steps if strict else []))
        if s["id"] != "frontmatter_budget"
    ]
    if ok:
        ai_fix_brief = build_ai_fix_brief(check_report)
    elif check_report.get("issues"):
        ai_fix_brief = build_ai_fix_brief(check_report)
        if non_step3_failures:
            extra_lines = ["", "Additional failed sandbox steps:"]
            for st in non_step3_failures:
                extra_lines.append(
                    f"- [STEP {st['step']} {st['status'].upper()} {st['id']}] "
                    f"(owner={st['owner']}): {_redact_path(str(st['detail']))}"
                )
            ai_fix_brief = ai_fix_brief + "\n" + "\n".join(extra_lines)
    else:
        brief_lines = [
            "Please fix the following failed sandbox verification steps without weakening core rules:",
            f"- Strict mode: {strict}",
            f"- Failed steps: {len(failed_steps)}",
            "",
            "Sandbox step failures:",
        ]
        for st in (non_step3_failures or failed_steps or warn_steps):
            brief_lines.append(
                f"- [STEP {st['step']} {st['status'].upper()} {st['id']}] "
                f"(owner={st['owner']}): {_redact_path(str(st['detail']))}"
            )
        ai_fix_brief = "\n".join(brief_lines)

    return {
        "ok": ok,
        "strict": strict,
        "target_hosts": target_hosts,
        "steps": steps,
        "failed_count": len(failed_steps),
        "needs_confirmation": safety_status == "needs_confirm",
        "who_can_fix": sorted({s["owner"] for s in failed_steps}) if failed_steps else [],
        "check_report": check_report,
        "ai_fix_brief": ai_fix_brief,
    }
