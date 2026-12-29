#!/usr/bin/env python3
"""Zero-dependency turnkey launcher for reuse-before-build (RBB) Studio and MCP."""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import shlex
import signal
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent
PAGES: tuple[str, ...] = (
    "workshop.html",
    "index.html",
    "compare.html",
    "evidence.html",
)


def is_loopback_host(host: str) -> bool:
    """Return True only when *host* resolves syntactically to a loopback address."""
    cleaned = host.strip().lower()
    if not cleaned:
        return False
    if cleaned == "localhost":
        return True
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1].strip()
    try:
        return ipaddress.ip_address(cleaned).is_loopback
    except ValueError:
        return False


def build_mcp_snippets(repo_root: Path, python_exe: str) -> str:
    """Build ready-to-paste MCP client configs for Claude Code, Cursor, Codex, and DSH."""
    root_str = str(repo_root.resolve())
    py_str = str(python_exe)

    json_server = {
        "command": py_str,
        "args": ["-m", "mcp.server"],
        "cwd": root_str,
        "env": {"PYTHONPATH": root_str},
    }
    mcp_servers_block = json.dumps(
        {"mcpServers": {"reuse-before-build": json_server}},
        indent=2,
    )

    claude_cli_payload = json.dumps(json_server)
    codex_toml = "\n".join(
        [
            "[mcp_servers.reuse-before-build]",
            f"command = {json.dumps(py_str, ensure_ascii=False)}",
            'args = ["-m", "mcp.server"]',
            f"cwd = {json.dumps(root_str, ensure_ascii=False)}",
            f"env = {{ PYTHONPATH = {json.dumps(root_str, ensure_ascii=False)} }}",
        ]
    )

    sections = [
        "# reuse-before-build (RBB) MCP Server Configuration",
        f"# Repo root: {root_str}",
        f"# Python:    {py_str}",
        "",
        "## 1. Claude Code (.mcp.json or `claude mcp add-json`)",
        mcp_servers_block,
        "",
        f"# Or register via CLI:\n# claude mcp add-json reuse-before-build {shlex.quote(claude_cli_payload)}",
        "",
        "## 2. Cursor (.cursor/mcp.json or ~/.cursor/mcp.json)",
        mcp_servers_block,
        "",
        "## 3. Codex (~/.codex/config.toml)",
        codex_toml,
        "",
        "## 4. DSH (MCP Servers JSON)",
        mcp_servers_block,
    ]
    return "\n".join(sections)


def _format_url_host(bind_host: str) -> str:
    cleaned = bind_host.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1].strip()
    if not cleaned:
        return "127.0.0.1"
    try:
        ip = ipaddress.ip_address(cleaned)
    except ValueError:
        if ":" in cleaned:
            return f"[{cleaned}]"
        return cleaned
    if ip.is_unspecified:
        return "[::1]" if ip.version == 6 else "127.0.0.1"
    if ip.version == 6:
        return f"[{ip.compressed}]"
    return str(ip)


def _print_banner(base_url: str, entry_page: str, bind_host: str) -> None:
    entry_url = f"{base_url}/{entry_page}"
    lines = [
        "=" * 64,
        "reuse-before-build (RBB) Local Studio",
        "=" * 64,
        f"Studio URL : {entry_url}",
        f"Listening  : {bind_host} ({base_url})",
        "",
        "Key pages:",
        f"  - Skill Workshop    : {base_url}/workshop.html",
        f"  - Host Studio       : {base_url}/index.html",
        f"  - Compare           : {base_url}/compare.html",
        f"  - Evidence Workbench: {base_url}/evidence.html",
        "",
        "MCP stdio server:",
        "  python -m mcp.server",
        "  (Run `python start.py --print-mcp` for Claude Code / Cursor / Codex / DSH snippets)",
        "",
        "Press Ctrl+C to stop.",
        "=" * 64,
    ]
    print("\n".join(lines), flush=True)


def _open_browser_safely(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:
        pass


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Zero-dependency launcher for reuse-before-build Local Studio",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="Bind host (default: 127.0.0.1, or 0.0.0.0 when --allow-lan is set without --host; non-loopback requires --allow-lan)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8787,
        help="Port to bind (default: 8787)",
    )
    parser.add_argument(
        "--page",
        default="workshop.html",
        choices=PAGES,
        help="Initial page to open in browser (default: workshop.html)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the browser",
    )
    parser.add_argument(
        "--print-mcp",
        action="store_true",
        help="Print ready-to-paste MCP configs (Claude Code, Cursor, Codex, DSH) and exit",
    )
    parser.add_argument(
        "--allow-lan",
        action="store_true",
        help="Allow binding non-loopback host (requires --token or RBB_SERVER_TOKEN)",
    )
    parser.add_argument(
        "--token",
        default="",
        help="Bearer token (required when --allow-lan is enabled)",
    )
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
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue

    args = parse_args(argv)

    if args.print_mcp:
        print(build_mcp_snippets(REPO_ROOT, sys.executable))
        return 0

    if args.port < 1 or args.port > 65535:
        print(f"ERROR: --port must be between 1 and 65535 (got {args.port})", file=sys.stderr)
        return 2

    if args.host is None:
        bind_host = "0.0.0.0" if args.allow_lan else "127.0.0.1"
    else:
        bind_host = args.host.strip()
        if bind_host.startswith("[") and bind_host.endswith("]"):
            bind_host = bind_host[1:-1].strip()
        if not bind_host:
            print("ERROR: --host cannot be empty", file=sys.stderr)
            return 2

    if not is_loopback_host(bind_host) and not args.allow_lan:
        print(
            f"ERROR: refusing to bind non-loopback host '{bind_host}' without --allow-lan",
            file=sys.stderr,
        )
        return 2

    effective_token = args.token.strip() or os.environ.get("RBB_SERVER_TOKEN", "").strip()
    if args.allow_lan and not effective_token:
        print(
            "ERROR: --allow-lan requires an explicit --token or RBB_SERVER_TOKEN",
            file=sys.stderr,
        )
        return 2

    workspace = args.workspace.strip() or None

    repo_str = str(REPO_ROOT)
    if repo_str not in sys.path:
        sys.path.insert(0, repo_str)

    from server.app import EvidenceHTTPServer, EvidenceService

    try:
        service = EvidenceService(workspace_root=workspace)
    except (OSError, ValueError) as exc:
        print(f"ERROR: failed to initialize service: {exc}", file=sys.stderr)
        return 1

    try:
        httpd = EvidenceHTTPServer(
            (bind_host, args.port),
            service,
            auth_token=effective_token,
            allow_lan=args.allow_lan,
            allowed_hosts=args.allowed_host,
        )
    except (OSError, ValueError) as exc:
        print(f"ERROR: failed to bind {bind_host}:{args.port}: {exc}", file=sys.stderr)
        return 1

    url_host = _format_url_host(bind_host)
    base_url = f"http://{url_host}:{args.port}"
    entry_url = f"{base_url}/{args.page}"
    _print_banner(base_url, args.page, bind_host)

    timer: threading.Timer | None = None
    if not args.no_browser:
        timer = threading.Timer(0.6, _open_browser_safely, args=(entry_url,))
        timer.daemon = True
        timer.start()

    prev_sigterm = None
    sigterm_registered = False
    if hasattr(signal, "SIGTERM") and threading.current_thread() is threading.main_thread():
        shutdown_triggered = threading.Event()

        def _handle_sigterm(_signum: int, _frame: object) -> None:
            if not shutdown_triggered.is_set():
                shutdown_triggered.set()
                threading.Thread(target=httpd.shutdown, daemon=True).start()

        try:
            prev_sigterm = signal.signal(signal.SIGTERM, _handle_sigterm)
            sigterm_registered = True
        except (OSError, ValueError):
            sigterm_registered = False

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if sigterm_registered and hasattr(signal, "SIGTERM"):
            try:
                signal.signal(signal.SIGTERM, prev_sigterm)
            except (OSError, ValueError):
                pass
        if timer is not None:
            timer.cancel()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
