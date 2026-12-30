#!/usr/bin/env python3
"""Full end-to-end repository verification gate for reuse-before-build.

Runs every integrity, compilation, web sync, evidence contract, MCP handshake,
and self-modifiability check in one command.

Usage:
    python scripts/full_verify.py                # run all checks including tests
    python scripts/full_verify.py --no-tests     # skip nested test runner (for CI / unit tests)
    python scripts/full_verify.py --json         # emit machine-readable JSON report
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

__version__ = "1.3.16"

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.audit import audit_local_repo  # noqa: E402


def _utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


def _utf8_env() -> dict[str, str]:
    return {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


def _run_step(name: str, cmd: list[str], timeout: int = 120) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            env=_utf8_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "name": name,
            "ok": False,
            "exit_code": 124,
            "summary": f"timed out after {timeout}s",
        }
    except OSError as exc:
        return {
            "name": name,
            "ok": False,
            "exit_code": 1,
            "summary": str(exc)[:200],
        }
    output_lines = [ln.strip() for ln in (proc.stdout + "\n" + proc.stderr).splitlines() if ln.strip()]
    summary = output_lines[-1][:200] if output_lines else f"exit {proc.returncode}"
    return {
        "name": name,
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "summary": summary,
    }


def _check_mcp_handshake() -> dict[str, Any]:
    payload = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "rbb_pack", "arguments": {"host": "claude-code"}},
                }
            ),
        ]
    ) + "\n"
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "mcp.server"],
            cwd=str(ROOT),
            env=_utf8_env(),
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        return {"name": "mcp_stdio_handshake", "ok": False, "exit_code": 124, "summary": "timed out after 30s"}
    except OSError as exc:
        return {"name": "mcp_stdio_handshake", "ok": False, "exit_code": 1, "summary": str(exc)[:200]}

    if proc.returncode != 0:
        return {
            "name": "mcp_stdio_handshake",
            "ok": False,
            "exit_code": proc.returncode,
            "summary": (proc.stderr or proc.stdout or f"exit {proc.returncode}")[:200],
        }
    try:
        responses = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
        if len(responses) != 3 or not all(isinstance(r, dict) for r in responses):
            raise ValueError(f"expected 3 JSON-RPC response objects, got {len(responses)}")

        init_resp, list_resp, call_resp = responses
        init_ok = (
            not isinstance(init_resp.get("id"), bool)
            and init_resp.get("id") == 1
            and "result" in init_resp
            and isinstance(init_resp["result"], dict)
            and "error" not in init_resp
        )
        list_ok = (
            not isinstance(list_resp.get("id"), bool)
            and list_resp.get("id") == 2
            and "error" not in list_resp
        )
        call_id_ok = (
            not isinstance(call_resp.get("id"), bool)
            and call_resp.get("id") == 3
            and "error" not in call_resp
        )
        tools = [t["name"] for t in list_resp["result"]["tools"]]
        call_result = call_resp["result"]
        if not isinstance(call_result, dict):
            raise TypeError("tools/call result is not an object")
        pack_ok = (
            call_id_ok
            and not call_result.get("isError")
            and bool(call_result["structuredContent"]["entry"]["sha256"])
        )
        ok = init_ok and list_ok and len(tools) == 8 and pack_ok
        summary = f"{len(tools)} MCP tools ({', '.join(tools)}), rbb_pack ok={pack_ok}"
        if not init_ok:
            summary += ", init ok=False"
        if not list_ok:
            summary += ", tools/list invalid"
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        return {"name": "mcp_stdio_handshake", "ok": False, "exit_code": 1, "summary": str(exc)[:200]}
    return {"name": "mcp_stdio_handshake", "ok": ok, "exit_code": 0 if ok else 1, "summary": summary}


def _check_self_audit() -> dict[str, Any]:
    report = audit_local_repo(ROOT)
    red_signals = [s for s in report["signals"] if s["severity"] == "red"]
    ok = report["gate"] != "red" and not red_signals and not report["red_flags"]
    stats = report["stats"]
    summary = (
        f"gate={report['gate']}, files={stats['source_files']} src / {stats['test_files']} tests, "
        f"assertions={stats['real_assertions']}, red_signals={len(red_signals)}, red_flags={len(report['red_flags'])}"
    )
    return {"name": "self_modifiability_audit", "ok": ok, "exit_code": 0 if ok else 1, "summary": summary}


def run_all(*, skip_tests: bool = False) -> dict[str, Any]:
    py = sys.executable
    steps = [
        _run_step("canonical_en", [py, "scripts/verify_localized.py", "SKILL.md", "--canonical"]),
        _run_step("canonical_zh", [py, "scripts/verify_localized.py", "references/zh-guide.md", "--canonical"]),
        _run_step("prompt_digests", [py, "scripts/prompt_digest.py", "--verify"]),
        _run_step("compiler_54_hosts", [py, "-m", "compiler.compile", "--check"]),
        _run_step("web_hosts_sync", [py, "scripts/export_web_hosts.py", "--check"]),
        _run_step("evidence_contract", [py, "scripts/build_evidence.py", "--check", "--no-tests"]),
        _check_mcp_handshake(),
        _check_self_audit(),
    ]
    if not skip_tests:
        steps.append(_run_step("offline_tests", [py, "-m", "unittest", "discover", "-s", "tests"], timeout=180))

    passed = sum(1 for s in steps if s["ok"])
    return {
        "ok": passed == len(steps),
        "passed": passed,
        "total": len(steps),
        "steps": steps,
    }


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    parser = argparse.ArgumentParser(description="Run full end-to-end verification across reuse-before-build")
    parser.add_argument("--no-tests", action="store_true", help="Skip nested unittest discovery")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    args = parser.parse_args(argv)

    result = run_all(skip_tests=args.no_tests)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for step in result["steps"]:
            tag = "PASS" if step["ok"] else "FAIL"
            print(f"{tag:<6} {step['name']:<26} {step['summary']}")
        print(f"\nTOTAL  {result['passed']}/{result['total']} checks passed")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
