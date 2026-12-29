#!/usr/bin/env python3
"""Universal AI Skill Workshop CLI (`python -m workshop.cli`).

Subcommands:
    templates   List starter skill templates
    new         Scaffold a multi-host-ready AI skill directory
    check       Structured multi-host linter (--strict / --fix / --json)
    sandbox     7-step dry-run verification sandbox
    pack        Compile & bundle any skill for DSH / Claude / Codex / Cursor / GPTs / all 54 hosts
"""

from __future__ import annotations

import argparse
import json
import sys

from workshop.checker import auto_fix_skill, check_skill
from workshop.packager import write_skill_bundle
from workshop.sandbox import run_sandbox
from workshop.scaffold import scaffold_skill
from workshop.templates import list_templates


def _utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


def _parse_hosts_arg(raw_hosts: str | None) -> list[str] | None:
    if raw_hosts is None or raw_hosts == "":
        return None
    parsed = list(dict.fromkeys(h.strip() for h in raw_hosts.split(",") if h.strip()))
    if not parsed:
        msg = f"--hosts must contain at least one non-empty host slug; got {raw_hosts!r}"
        raise ValueError(msg)
    return parsed


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    parser = argparse.ArgumentParser(description="Universal AI Skill Workshop (54+ hosts)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_tpl = sub.add_parser("templates", help="List built-in skill templates")
    p_tpl.add_argument("--json", action="store_true", help="Output JSON")

    p_new = sub.add_parser("new", help="Scaffold a new multi-host AI skill")
    p_new.add_argument("--name", required=True, help="Skill name (converted to kebab-case slug)")
    p_new.add_argument("--goal", required=True, help="One-sentence goal of the skill")
    p_new.add_argument("--template", default="workflow-skill", help="Template id")
    p_new.add_argument("--out-dir", required=True, help="Parent directory where <slug>/ is created")
    p_new.add_argument("--license", default="MIT", help="SPDX license identifier")

    p_chk = sub.add_parser("check", help="Run structured multi-host skill verification")
    p_chk.add_argument("target", help="Skill directory or SKILL.md path")
    p_chk.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    p_chk.add_argument("--fix", action="store_true", help="Auto-fix deterministic hygiene issues first")
    p_chk.add_argument("--json", action="store_true", help="Output JSON report")

    p_sbx = sub.add_parser("sandbox", help="Run 7-step dry-run verification sandbox")
    p_sbx.add_argument("target", help="Skill directory or SKILL.md path")
    p_sbx.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    p_sbx.add_argument("--hosts", default="", help="Comma-separated host slugs (default: 6 representative hosts)")
    p_sbx.add_argument("--json", action="store_true", help="Output JSON report")

    p_pack = sub.add_parser("pack", help="Compile & bundle any skill for target AI hosts")
    p_pack.add_argument("target", help="Skill directory or SKILL.md path")
    p_pack.add_argument("--out-dir", required=True, help="Output bundle directory")
    p_pack.add_argument("--hosts", default="", help="Comma-separated host slugs (empty = all 54 hosts)")
    p_pack.add_argument("--no-zip", action="store_true", help="Skip creating .zip and SHA256SUMS")
    p_pack.add_argument("--strict", action="store_true", help="Fail if any host budget or guardrail overflows")
    p_pack.add_argument("--json", action="store_true", help="Output JSON report")

    args = parser.parse_args(argv)

    try:
        if args.command == "templates":
            tpls = list_templates()
            if args.json:
                print(json.dumps(tpls, ensure_ascii=False, indent=2))
            else:
                for t in tpls:
                    print(f"- {t['id']:<18} {t['title']} — {t['summary']}")
            return 0

        if args.command == "new":
            created_dir, files = scaffold_skill(
                name=args.name,
                goal=args.goal,
                out_dir=args.out_dir,
                template_id=args.template,
                license_spdx=args.license,
            )
            print(f"OK  created {created_dir} ({len(files)} files)")
            return 0

        if args.command == "check":
            fixed: list[str] = []
            if args.fix:
                fixed = auto_fix_skill(args.target)
                if fixed and not args.json:
                    print("AUTO-FIX: " + ", ".join(fixed))
            report = check_skill(args.target, strict=args.strict)
            if args.fix:
                report["auto_fix_actions"] = fixed
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                state = "PASS" if report["ok"] else "FAIL"
                print(f"{state}  errors={report['error_count']} warnings={report['warning_count']} strict={report['strict']}")
                for iss in report["issues"]:
                    print(f"  [{iss['severity'].upper()} {iss['code']}] {iss['file']}:{iss['line']} — {iss['message']}")
            return 0 if report["ok"] else 1

        if args.command == "sandbox":
            hosts = _parse_hosts_arg(args.hosts)
            report = run_sandbox(args.target, strict=args.strict, hosts=hosts)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                for st in report["steps"]:
                    print(f"  {st['step']}. [{st['status'].upper():<13}] {st['label']} — {st['detail']}")
                print(f"\nRESULT: {'PASS' if report['ok'] else 'FAIL'} (hosts={len(report['target_hosts'])})")
            return 0 if report["ok"] else 1

        if args.command == "pack":
            hosts = _parse_hosts_arg(args.hosts)
            out = write_skill_bundle(args.target, args.out_dir, hosts=hosts, make_zip=not args.no_zip)
            bad_entries = [
                e for e in out["manifest"]["entries"]
                if not e["budget"]["ok"] or e.get("guardrail_overflow")
            ]
            ok = len(bad_entries) == 0 if args.strict else True
            if args.json:
                payload = {
                    **out,
                    "ok": ok,
                    "strict": args.strict,
                    "budget_failures": [
                        {
                            "host": e["host"],
                            "used": e["budget"]["used"],
                            "limit": e["budget"]["limit"],
                            "guardrail_overflow": bool(e.get("guardrail_overflow")),
                        }
                        for e in bad_entries
                    ],
                }
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                status = "FAIL" if (args.strict and bad_entries) else ("WARN" if bad_entries else "OK")
                print(
                    f"{status}  packed {out['manifest']['skill']} for {out['manifest']['host_count']} hosts -> {out['out_dir']}"
                )
                for e in bad_entries:
                    reason = "guardrail_overflow" if e.get("guardrail_overflow") else "over_budget"
                    print(
                        f"  WARNING [{reason}] {e['host']}: {e['budget']['used']}/{e['budget']['limit']} {e['budget']['unit']}"
                    )
            return 1 if (args.strict and bad_entries) else 0
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR: unexpected {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
