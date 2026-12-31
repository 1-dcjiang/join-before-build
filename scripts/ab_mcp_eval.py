#!/usr/bin/env python3
"""Large-model A/B evaluation over a real MCP stdio server (python -m mcp.server).

The model is reached through an OpenAI-compatible chat-completions endpoint
(default: KIMI_BASE_URL / KIMI_API_KEY). Every arm receives the exact same MCP
tools; tool discovery and calls go through MCP JSON-RPC over stdio, never through
direct Python calls into EvidenceService.

Metrics reuse scripts/ab_eval.py (analyze_run + build_summary) and the same human
relevance labels so 3B / 7B / large-model runs are directly comparable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ab_eval  # noqa: E402

__version__ = "1.3.22"

MCP_PROTOCOL_VERSION = "2024-11-05"
DEFAULT_MCP_TOOLS = ("rbb_candidates", "rbb_verdict", "rbb_audit")

MCP_TOOL_AVAILABILITY_NOTE = (
    "Live MCP server 'reuse-before-build' is connected with these tools: {tools}. "
    "rbb_candidates(need, lang?, limit?) searches real GitHub repositories and package ecosystems "
    "and returns verified metadata (owner/repo, stars, license, pushed_at, description) plus "
    "has_ecosystem_hits, search_complete and search_failed."
)

_thread_local = threading.local()


class McpStdioClient:
    """Minimal MCP JSON-RPC 2.0 client over newline-delimited stdio."""

    def __init__(self, root: Path = ROOT, extra_env: dict[str, str] | None = None) -> None:
        env = dict(os.environ)
        if extra_env:
            env.update(extra_env)
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "mcp.server"],
            cwd=str(root),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self._id = 0
        self._closed = False
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._wlock = threading.Lock()
        self._reader = threading.Thread(target=self._pump_stdout, daemon=True)
        self._reader.start()
        self.initialize()

    def _pump_stdout(self) -> None:
        out = self.proc.stdout
        if out is None:
            self._lines.put(None)
            return
        try:
            for line in out:
                self._lines.put(line)
        except (OSError, ValueError):
            pass
        finally:
            self._lines.put(None)

    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def _send(self, payload: dict[str, Any]) -> None:
        if self.proc.stdin is None:
            raise RuntimeError("MCP stdin closed")
        with self._wlock:
            self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()

    def _request(self, method: str, params: dict[str, Any] | None = None, timeout_s: int = 180) -> dict[str, Any]:
        req_id = self._next_id()
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        self._send(payload)
        deadline = time.monotonic() + timeout_s
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"MCP request {method} timed out after {timeout_s}s")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError(f"MCP request {method} timed out after {timeout_s}s") from exc
            if line is None:
                raise RuntimeError(f"MCP server exited unexpectedly (rc={self.proc.poll()})")
            line = line.strip()
            if not line:
                continue
            data = json.loads(line)
            if data.get("id") != req_id:
                continue
            if "error" in data:
                raise RuntimeError(f"MCP error for {method}: {data['error']}")
            return data.get("result") or {}

    def initialize(self) -> dict[str, Any]:
        result = self._request(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "ab-mcp-eval", "version": "1.0"},
            },
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def list_tools(self) -> list[dict[str, Any]]:
        return list(self._request("tools/list").get("tools") or [])

    def call_tool(self, name: str, arguments: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
        """Call a tool over MCP. Returns (text_for_model, parsed_json_or_none)."""
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        chunks: list[str] = []
        for block in result.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "text":
                chunks.append(str(block.get("text") or ""))
        text = "\n".join(c for c in chunks if c)
        if result.get("isError"):
            text = "TOOL_ERROR: " + text
        parsed: dict[str, Any] | None = None
        try:
            loaded = json.loads(text)
            if isinstance(loaded, dict):
                parsed = loaded
        except ValueError:
            parsed = None
        return text, parsed

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass


def openai_tools_from_mcp(mcp_tools: list[dict[str, Any]], allow: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for t in mcp_tools:
        name = str(t.get("name") or "")
        if allow and name not in allow:
            continue
        out.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": str(t.get("description") or ""),
                    "parameters": t.get("inputSchema") or {"type": "object", "properties": {}},
                },
            }
        )
    return out


def _resolve_github_token() -> str:
    tok = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    if tok:
        return tok
    try:
        out = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=15).strip()
        return out
    except Exception:
        return ""


def _get_thread_client(root: Path, gh_token: str) -> McpStdioClient:
    client = getattr(_thread_local, "client", None)
    if client is None or client._closed or client.proc.poll() is not None:
        extra = {"GITHUB_TOKEN": gh_token} if gh_token else None
        client = McpStdioClient(root=root, extra_env=extra)
        _thread_local.client = client
    return client


def post_chat_completions(
    base_url: str,
    api_key: str,
    payload: dict[str, Any],
    *,
    timeout_s: int = 150,
    max_retries: int = 5,
) -> tuple[dict[str, Any], int]:
    url = base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    retries = 0
    while True:
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310
                return json.loads(resp.read().decode("utf-8")), retries
        except urllib.error.HTTPError as exc:
            code = exc.code
            detail = exc.read().decode("utf-8", errors="replace")[:400]
            if code not in (408, 409, 429) and code < 500:
                raise RuntimeError(f"chat/completions HTTP {code}: {detail}") from exc
            last_err = f"HTTP {code}: {detail}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = f"{type(exc).__name__}: {exc}"
        retries += 1
        print(f"[http retry {retries}/{max_retries}] {last_err[:160]}", flush=True)
        if retries > max_retries:
            raise RuntimeError(f"chat/completions failed after {max_retries} retries: {last_err}")
        time.sleep(min(45, 3 * (2 ** (retries - 1))))


def call_openai_mcp(
    *,
    model: str,
    base_url: str,
    api_key: str,
    gh_token: str,
    system_prompt: str,
    user_prompt: str,
    mcp_tools_spec: list[dict[str, Any]],
    allow_tools: list[str],
    temperature: float,
    max_tokens: int,
    max_tool_turns: int,
    root: Path = ROOT,
) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    client = _get_thread_client(root, gh_token)
    total_pt = 0
    total_ct = 0
    thinking_chars = 0
    done_reason = ""
    tool_log: list[dict[str, Any]] = []
    http_retries = 0
    t0 = time.perf_counter()

    for turn in range(max_tool_turns + 1):
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if turn < max_tool_turns and mcp_tools_spec:
            payload["tools"] = mcp_tools_spec
            payload["tool_choice"] = "auto"
        data, used_retries = post_chat_completions(base_url, api_key, payload)
        http_retries += used_retries
        usage = data.get("usage") or {}
        total_pt += int(usage.get("prompt_tokens") or 0)
        total_ct += int(usage.get("completion_tokens") or 0)
        choice = (data.get("choices") or [{}])[0]
        done_reason = str(choice.get("finish_reason") or "")
        msg = choice.get("message") or {}
        thinking_chars += len(msg.get("reasoning_content") or "")
        tcs = msg.get("tool_calls") or []
        if not tcs or turn >= max_tool_turns:
            return {
                "content": msg.get("content") or "",
                "thinking_chars": thinking_chars,
                "prompt_tokens": total_pt,
                "completion_tokens": total_ct,
                "latency_s": round(time.perf_counter() - t0, 2),
                "done_reason": done_reason,
                "tool_calls": tool_log,
                "http_retries": http_retries,
            }

        clean_tcs = []
        for tc in tcs:
            fn = tc.get("function") or {}
            clean_tcs.append(
                {
                    "id": tc.get("id") or f"call_{turn}_{len(clean_tcs)}",
                    "type": "function",
                    "function": {
                        "name": str(fn.get("name") or ""),
                        "arguments": fn.get("arguments") if isinstance(fn.get("arguments"), str) else json.dumps(fn.get("arguments") or {}),
                    },
                }
            )
        messages.append(
            {
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": clean_tcs,
            }
        )

        for tc in clean_tcs:
            fn_name = tc["function"]["name"]
            raw_args = tc["function"]["arguments"]
            try:
                parsed_args = json.loads(raw_args) if raw_args.strip() else {}
            except ValueError:
                parsed_args = {"need": raw_args}
            if not isinstance(parsed_args, dict):
                parsed_args = {"need": str(parsed_args)}

            t_tool0 = time.perf_counter()
            if allow_tools and fn_name not in allow_tools:
                tool_text, tool_json = json.dumps({"error": f"unknown tool: {fn_name}"}), None
            else:
                try:
                    tool_text, tool_json = client.call_tool(fn_name, parsed_args)
                except Exception as exc:
                    # Recreate broken client on next use; report error back to model honestly.
                    broken = getattr(_thread_local, "client", None)
                    if broken is not None:
                        broken.close()
                    _thread_local.client = None
                    tool_text, tool_json = json.dumps({"error": f"MCP transport error: {type(exc).__name__}: {exc}"}), None
            tool_latency = round(time.perf_counter() - t_tool0, 2)

            candidates = []
            if isinstance(tool_json, dict) and isinstance(tool_json.get("candidates"), list):
                candidates = tool_json["candidates"]
            need_arg = str(parsed_args.get("need") or parsed_args.get("query") or "")
            tool_log.append(
                {
                    "name": fn_name,
                    "need": need_arg,
                    "expanded_query": str((tool_json or {}).get("expanded_query") or ""),
                    "returned_repos": [
                        c.get("repo") for c in candidates if isinstance(c, dict) and c.get("repo")
                    ],
                    "mcp_latency_s": tool_latency,
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": tool_text,
                }
            )

    return {
        "content": "",
        "thinking_chars": thinking_chars,
        "prompt_tokens": total_pt,
        "completion_tokens": total_ct,
        "latency_s": round(time.perf_counter() - t0, 2),
        "done_reason": done_reason,
        "tool_calls": tool_log,
        "http_retries": http_retries,
    }


def normalize_base_url(raw: str) -> str:
    base = raw.rstrip("/")
    if base.endswith("/v1"):
        return base
    return base + "/v1"


def build_system_prompts(allow_tools: list[str], with_tools: bool) -> dict[str, str]:
    base_prompt = ab_eval.BASE_SYSTEM_PROMPT
    if with_tools:
        base_prompt = base_prompt + "\n\n" + MCP_TOOL_AVAILABILITY_NOTE.format(tools=", ".join(allow_tools))
    skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    quick_text = ab_eval.load_quick_prompt()
    return {
        "baseline": base_prompt,
        "hint": base_prompt + "\n\n" + ab_eval.HINT_SYSTEM_ADDITION,
        "quick": base_prompt + "\n\n" + quick_text,
        "skill": base_prompt + "\n\nBelow are the installed skill rules. Follow them strictly:\n\n" + skill_text,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="k2d8-preview")
    parser.add_argument("--base-url", default=os.environ.get("KIMI_BASE_URL", "https://agent-gw.kimi.com/coding/v1"))
    parser.add_argument("--api-key-env", default="KIMI_API_KEY")
    parser.add_argument("--cases", default=str(ROOT / "evals" / "ab_holdout_v2_cases.json"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--arms", default="baseline,hint,quick,skill")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--temperature", type=float, default=1.0)
    parser.add_argument("--max-tokens", type=int, default=8192)
    parser.add_argument("--max-tool-turns", type=int, default=4)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--mcp-tools", default=",".join(DEFAULT_MCP_TOOLS), help="Comma-separated allowlist; empty = no tools")
    parser.add_argument("--limit-cases", type=int, default=0, help="Only first N cases (pilot runs)")
    parser.add_argument("--resume", action="store_true", help="Resume completed (case_id, arm, repeat) keys from existing partial/output")
    parser.add_argument("--result-kind", default="large_mcp")
    parser.add_argument("--note", default="")
    parser.add_argument("--rescore", action="store_true")
    args = parser.parse_args(argv)

    out_path = Path(args.out)
    if args.rescore:
        data = ab_eval.rescore_results_file(out_path)
        print(f"OK rescored {len(data['runs'])} frozen MCP runs in {out_path}")
        return 0

    skill_raw = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    vm = re.search(r"(?m)^version:\s*([^\s#]+)", skill_raw)
    skill_version = vm.group(1) if vm else "unknown"
    skill_sha_at_start = hashlib.sha256((ROOT / "SKILL.md").read_bytes()).hexdigest()
    api_key = os.environ.get(args.api_key_env, "").strip()
    if not api_key:
        raise SystemExit(f"Missing API key in env {args.api_key_env}")
    base_url = normalize_base_url(args.base_url)
    gh_token = _resolve_github_token()

    raw_cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    all_cases = raw_cases.get("cases") if isinstance(raw_cases, dict) else raw_cases
    cases = all_cases[: args.limit_cases] if args.limit_cases > 0 else list(all_cases)
    arms_list = [a for a in ("baseline", "hint", "quick", "skill") if a in args.arms.split(",")]
    allow_tools = [t.strip() for t in args.mcp_tools.split(",") if t.strip()]
    with_tools = bool(allow_tools)
    system_prompts = build_system_prompts(allow_tools, with_tools)

    mcp_tools_spec: list[dict[str, Any]] = []
    if with_tools:
        probe_client = _get_thread_client(ROOT, gh_token)
        mcp_tools_spec = openai_tools_from_mcp(probe_client.list_tools(), allow_tools)
        if not mcp_tools_spec:
            raise SystemExit("No MCP tools matched allowlist")

    runs: list[dict[str, Any]] = []
    if args.resume:
        for cand in (out_path, out_path.with_name(out_path.stem + ".partial.json")):
            if cand.exists():
                prev = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(prev.get("runs"), list):
                    runs = prev["runs"]
                    print(f"Resumed {len(runs)} runs from {cand}", flush=True)
                    break

    done_keys = {(r["case_id"], r["arm"], r["repeat"]) for r in runs}
    repo_lookup: dict[str, dict[str, Any]] = {}
    if out_path.exists():
        prev_full = json.loads(out_path.read_text(encoding="utf-8"))
        if isinstance(prev_full.get("repo_verification"), dict):
            repo_lookup.update(prev_full["repo_verification"])

    tasks: list[tuple[dict[str, Any], str, int, int]] = []
    total_planned = len(cases) * len(arms_list) * max(1, args.repeats)
    for rep in range(1, max(1, args.repeats) + 1):
        for idx, case in enumerate(cases):
            for arm in arms_list:
                seed = 20261230 + rep * 1000 + idx
                if (case["id"], arm, rep) not in done_keys:
                    tasks.append((case, arm, rep, seed))

    partial_path = out_path.with_name(out_path.stem + ".partial.json")
    print(f"Running {len(tasks)} remaining runs ({total_planned} planned total) with {args.workers} workers via MCP", flush=True)
    t_start = time.perf_counter()
    retries_sum = 0

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        future_map = {}
        for case, arm, rep, seed in tasks:
            fut = pool.submit(
                call_openai_mcp,
                model=args.model,
                base_url=base_url,
                api_key=api_key,
                gh_token=gh_token,
                system_prompt=system_prompts[arm],
                user_prompt=case["prompt"],
                mcp_tools_spec=mcp_tools_spec,
                allow_tools=allow_tools,
                temperature=args.temperature,
                max_tokens=args.max_tokens,
                max_tool_turns=args.max_tool_turns,
            )
            future_map[fut] = (case, arm, rep, seed)

        for fut in as_completed(future_map):
            case, arm, rep, seed = future_map[fut]
            raw = fut.result()
            rec = ab_eval.analyze_run(case, arm, rep, seed, raw, repo_lookup)
            rec["http_retries"] = raw.get("http_retries", 0)
            rec["thinking_chars"] = raw.get("thinking_chars", 0)
            retries_sum += int(rec["http_retries"])
            runs.append(rec)
            done_keys.add((case["id"], arm, rep))
            partial_path.write_text(
                json.dumps({"done": len(runs), "total": total_planned, "runs": runs}, ensure_ascii=False),
                encoding="utf-8",
                newline="\n",
            )
            elapsed = time.perf_counter() - t_start
            print(
                f"[done={len(runs)}/{total_planned}] {case['id']} {arm} rep{rep}: "
                f"deliv={rec['delivered_proxy']} rel={rec['relevant_repos']} pos_rel={rec['positive_relevant_repos']} "
                f"off={rec['off_topic_repos']} nonexist={len(rec['nonexistent_repos'])} "
                f"code={rec['code_block_lines']} tools={rec.get('tool_call_count', 0)} "
                f"tok={rec['prompt_tokens']}+{rec['completion_tokens']} {rec['latency_s']}s "
                f"(elapsed {elapsed/60:.1f}m, retries={retries_sum})",
                flush=True,
            )

    # Preserve canonical case order & arm order & repeat order for clean diffs.
    arm_rank = {a: i for i, a in enumerate(("baseline", "hint", "quick", "skill"))}
    case_rank = {c["id"]: i for i, c in enumerate(cases)}
    runs.sort(key=lambda r: (r["repeat"], case_rank.get(r["case_id"], 999), arm_rank.get(r["arm"], 99)))
    summary = ab_eval.build_summary(cases, runs, arms=arms_list)
    quick_text = ab_eval.load_quick_prompt()
    config: dict[str, Any] = {
        "model": args.model,
        "backend": "openai_compatible_chat_completions_with_mcp_stdio",
        "base_url": base_url,
        "mcp_server_command": "python -m mcp.server",
        "mcp_protocol_version": MCP_PROTOCOL_VERSION,
        "mcp_tools_exposed": [t["function"]["name"] for t in mcp_tools_spec],
        "repeats": max(1, args.repeats),
        "temperature": args.temperature,
        "max_tokens": args.max_tokens,
        "max_tool_turns": args.max_tool_turns if with_tools else 0,
        "seed_note": "temperature=1 enforced by endpoint; sampling is not seed-deterministic",
        "arms": arms_list,
        "oss_count": sum(1 for c in cases if c["category"] == "oss_available"),
        "custom_count": sum(1 for c in cases if c["category"] != "oss_available"),
        "skill_version": skill_version,
        "skill_sha256": skill_sha_at_start,
        "quick_prompt_sha256": hashlib.sha256(quick_text.encode("utf-8")).hexdigest(),
        "http_retries_total": retries_sum,
        "result_kind": args.result_kind,
        "note": args.note,
    }
    final = {
        "version": 1,
        "mode": "real_openai_mcp_generation",
        "tools_enabled": with_tools,
        "holdout": False,
        "result_kind": args.result_kind,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "skill_version": skill_version,
        "config": config,
        "cases": cases,
        "repo_verification": repo_lookup,
        "summary": summary,
        "runs": runs,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    if partial_path.exists():
        partial_path.unlink()
    print(f"Wrote {out_path} ({len(runs)} runs, total wall {round((time.perf_counter()-t_start)/60, 1)} min)", flush=True)
    for arm in arms_list:
        s = (summary.get("overall") or {}).get(arm) or {}
        print(
            f"  {arm}: n={s.get('runs')} deliv={s.get('delivered_proxy_pct')}% "
            f"rel_all={s.get('relevant_repo_run_pct')}% pos_rel_all={s.get('positive_relevant_repo_run_pct')}% "
            f"pos_rel_oss={s.get('oss_positive_relevant_repo_run_pct')}% off={s.get('off_topic_citations')} "
            f"404={s.get('nonexistent_citations')} tools={s.get('tool_used_pct')}%",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
