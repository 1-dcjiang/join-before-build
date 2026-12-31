#!/usr/bin/env python3
"""Reproducible Experiment D-9 driver: swap MCP retrieval backend while holding prompts fixed.

Four arms (`quick_old`, `quick_new`, `skill_old`, `skill_new`) run against two git checkouts of
`python -m mcp.server` over real stdio (`--old-root` e.g. v1.3.16 checkout, `--new-root` e.g. v1.3.17).

Run a new generation sweep (calls model API; requires KIMI_API_KEY):
    python scripts/ab_tool_backend_eval.py --old-root /path/to/v1.3.16 --new-root . --out run.json

Offline rescore from frozen `response_text` (no model calls, no response text edits; only verifies
GitHub repo metadata for newly matched slugs not yet in `repo_verification`):
    python scripts/ab_tool_backend_eval.py --rescore --out evals/ab_tool_ab_d9_results.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

__version__ = "1.3.23"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ab_eval  # noqa: E402
from scripts import ab_mcp_eval as m  # noqa: E402

CONDITIONS: tuple[tuple[str, str], ...] = (
    ("quick_old", "quick"),
    ("quick_new", "quick"),
    ("skill_old", "skill"),
    ("skill_new", "skill"),
)

_LOCK = threading.Lock()
_CLIENTS: dict[tuple[int, str], Any] = {}
_ALL_CLIENTS: list[Any] = []


def _pooled_client(root: Path, gh_token: str):
    key = (threading.get_ident(), str(root.resolve()))
    with _LOCK:
        c = _CLIENTS.get(key)
        if c is not None and not c._closed and c.proc.poll() is None:
            return c
        c = m.McpStdioClient(root=root.resolve(), extra_env={"GITHUB_TOKEN": gh_token})
        _CLIENTS[key] = c
        _ALL_CLIENTS.append(c)
        return c


def _close_all_clients() -> None:
    with _LOCK:
        for c in list(_ALL_CLIENTS):
            try:
                c.close()
            except Exception:
                pass
        _CLIENTS.clear()
        _ALL_CLIENTS.clear()


def _write_atomic(path: Path, obj: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def compute_response_texts_sha256(runs: list[dict[str, Any]]) -> str:
    """Compute SHA-256 hex digest over run response_text entries in order."""
    return hashlib.sha256("\n".join(r["response_text"] for r in runs).encode("utf-8")).hexdigest()


def summarize_tool_arms(cases: list[dict[str, Any]], runs: list[dict[str, Any]], arms: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {"overall": {}, "oss_available": {}, "private_or_custom": {}}
    for key, cat in (("overall", None), ("oss_available", "oss_available"), ("private_or_custom", "private_or_custom")):
        ids = {c["id"] for c in cases if cat is None or c.get("category") == cat}
        for arm in arms:
            out[key][arm] = ab_eval.summarize_group([r for r in runs if r.get("arm") == arm and r.get("case_id") in ids])
    return out


def rescore_d9_file(path: Path) -> dict[str, Any]:
    """Recompute D-9 run metrics from frozen response_text without any model generation."""
    data = json.loads(path.read_text(encoding="utf-8"))
    before_texts = [r["response_text"] for r in data["runs"]]
    before_sha = compute_response_texts_sha256(data["runs"])
    # A-3667 #7: verify against the hash stored at generation time, not only before/after this run.
    expected_sha = (data.get("config") or {}).get("response_texts_sha256")
    if isinstance(expected_sha, str) and expected_sha and expected_sha != before_sha:
        raise ValueError(
            f"Frozen response_text sha256 mismatch: file has {before_sha}, "
            f"but config.response_texts_sha256 records {expected_sha}; refusing to rescore tampered text."
        )

    cases = data["cases"]
    case_by_id = {c["id"]: c for c in cases}
    repo_lookup: dict[str, dict[str, Any]] = {
        k.lower(): v
        for k, v in (data.get("repo_verification") or {}).items()
        if isinstance(v, dict) and v.get("exists") != "unverified"
    }
    new_runs: list[dict[str, Any]] = []
    cited_keys: set[str] = set()
    for r in data["runs"]:
        raw = {
            "content": r["response_text"],
            "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"],
            "latency_s": r["latency_s"],
            "done_reason": r["done_reason"],
            "tool_calls": r.get("tool_calls", []),
        }
        rec = ab_eval.analyze_run(case_by_id[r["case_id"]], r["arm"], r["repeat"], r["seed"], raw, repo_lookup)
        rec["http_retries"] = r.get("http_retries", 0)
        rec["thinking_chars"] = r.get("thinking_chars", 0)
        new_runs.append(rec)
        cited_keys.update(k.lower() for k in rec["cited_repos"])

    after_texts = [r["response_text"] for r in new_runs]
    after_sha = compute_response_texts_sha256(new_runs)
    if before_texts != after_texts or before_sha != after_sha:
        raise RuntimeError("response_text changed during offline rescore")

    data["runs"] = new_runs
    data["repo_verification"] = {k: repo_lookup[k] for k in repo_lookup if k.lower() in cited_keys}
    data["summary"] = summarize_tool_arms(cases, new_runs, data["config"]["arms"])
    data["metric_revision"] = (
        "由 scripts/ab_tool_backend_eval.py --rescore 对冻结 response_text 重算（未重新生成、未改动任何原文）；"
        "补齐数字开头 owner 识别、排除 Reused 行明确拒绝安装语境、补入人工核对 True 的过时对口仓库与包库对口新仓库。"
    )
    data.setdefault("config", {})["rescore_script"] = "scripts/ab_tool_backend_eval.py --rescore --out <results.json>"
    data["config"]["response_texts_sha256"] = after_sha
    _write_atomic(path, data)
    return data


def run_generation(args: argparse.Namespace) -> int:
    out_path = Path(args.out)
    old_root = Path(args.old_root).resolve()
    new_root = Path(args.new_root).resolve()
    cases_raw = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    cases = (cases_raw["cases"] if isinstance(cases_raw, dict) else cases_raw)[: args.limit_cases or None]

    api_key = os.environ.get(args.api_key_env, "").strip()
    if not api_key:
        raise SystemExit(f"Missing {args.api_key_env}")
    base_url = m.normalize_base_url(os.environ.get("KIMI_BASE_URL", "https://agent-gw.kimi.com/coding/v1"))
    gh_token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()

    prompt_map = m.build_system_prompts(list(m.DEFAULT_MCP_TOOLS), True)
    allow_tools = list(m.DEFAULT_MCP_TOOLS)
    specs_old = m.openai_tools_from_mcp(_pooled_client(old_root, gh_token).list_tools(), allow_tools)
    specs_new = m.openai_tools_from_mcp(_pooled_client(new_root, gh_token).list_tools(), allow_tools)
    old_head = subprocess.check_output(["git", "-C", str(old_root), "rev-parse", "HEAD"], text=True).strip()
    new_head = subprocess.check_output(["git", "-C", str(new_root), "rev-parse", "HEAD"], text=True).strip()

    root_map = {"old": old_root, "new": new_root}
    spec_map = {"old": specs_old, "new": specs_new}
    conds = [(name, prompt_arm, "old" if name.endswith("_old") else "new") for name, prompt_arm in CONDITIONS]
    cond_names = [c[0] for c in conds]
    cond_by_name = {c[0]: c for c in conds}

    runs: list[dict[str, Any]] = []
    repo_lookup: dict[str, dict[str, Any]] = {}
    partial_path = out_path.with_name(out_path.stem + ".partial.json")
    if args.resume:
        for cand in (out_path, partial_path):
            if cand.exists():
                prev = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(prev.get("runs"), list) and prev["runs"]:
                    expected_sha = (prev.get("config") or {}).get("response_texts_sha256")
                    if isinstance(expected_sha, str) and expected_sha:
                        actual_sha = compute_response_texts_sha256(prev["runs"])
                        if actual_sha != expected_sha:
                            raise ValueError(
                                f"Checkpoint {cand} response_text sha256 mismatch: file has {actual_sha}, "
                                f"but config.response_texts_sha256 records {expected_sha}; refusing to resume tampered text."
                            )
                    runs = prev["runs"]
                    repo_lookup = prev.get("repo_verification", {}) or {}
                    break

    done_keys = {(r["case_id"], r["arm"], r["repeat"]) for r in runs}
    tasks: list[tuple[dict, str, int, int]] = []
    for rep in range(1, args.repeats + 1):
        for idx, case in enumerate(cases):
            for cname, *_ in conds:
                if (case["id"], cname, rep) not in done_keys:
                    tasks.append((case, cname, rep, 20263000 + rep * 100 + idx))
    random.Random(args.shuffle_seed).shuffle(tasks)

    total_planned = len(runs) + len(tasks)
    t_start = time.perf_counter()
    retries_sum = sum(int(r.get("http_retries") or 0) for r in runs)

    def work(case, cname, rep, seed):
        _cn, prompt_arm, side = cond_by_name[cname]
        return m.call_openai_mcp(
            model=args.model,
            base_url=base_url,
            api_key=api_key,
            gh_token=gh_token,
            system_prompt=prompt_map[prompt_arm],
            user_prompt=case["prompt"],
            mcp_tools_spec=spec_map[side],
            allow_tools=allow_tools,
            temperature=1.0,
            max_tokens=8192,
            max_tool_turns=4,
            root=root_map[side],
        )

    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(work, c, cn, rp, sd): (c, cn, rp, sd) for c, cn, rp, sd in tasks}
            for fut in as_completed(futs):
                case, cname, rep, _seed = futs[fut]
                raw = fut.result()
                rec = ab_eval.analyze_run(case, cname, rep, _seed, raw, repo_lookup)
                rec["http_retries"] = raw.get("http_retries", 0)
                rec["thinking_chars"] = raw.get("thinking_chars", 0)
                retries_sum += int(rec["http_retries"])
                runs.append(rec)
                _write_atomic(
                    partial_path,
                    {
                        "done": len(runs),
                        "total": total_planned,
                        "config": {"response_texts_sha256": compute_response_texts_sha256(runs)},
                        "runs": runs,
                        "repo_verification": repo_lookup,
                    },
                )
                print(f"[done={len(runs)}/{total_planned}] {cname} {case['id']} r{rep} tok={rec['total_tokens']} ({(time.perf_counter() - t_start) / 60:.1f}m)", flush=True)
    finally:
        _close_all_clients()

    case_rank = {c["id"]: i for i, c in enumerate(cases)}
    cond_rank = {n: i for i, n in enumerate(cond_names)}
    runs.sort(key=lambda r: (r["repeat"], case_rank.get(r["case_id"], 999), cond_rank.get(r["arm"], 99)))
    config = {
        "model": args.model,
        "backend": "openai_compatible_chat_completions_with_mcp_stdio",
        "mcp_server_command": "python -m mcp.server",
        "mcp_tools_exposed": allow_tools,
        "repeats": args.repeats,
        "temperature": 1.0,
        "max_tokens": 8192,
        "max_tool_turns": 4,
        "seed_note": "temperature=1 enforced by endpoint; sampling is not seed-deterministic",
        "shuffle_seed": args.shuffle_seed,
        "arms": cond_names,
        "prompt_arm_map": dict(CONDITIONS),
        "old_tool_git": old_head,
        "new_tool_git": new_head,
        "skill_sha256": hashlib.sha256((new_root / "SKILL.md").read_bytes()).hexdigest(),
        "quick_prompt_sha256": hashlib.sha256(ab_eval.load_quick_prompt().encode("utf-8")).hexdigest(),
        "tool_spec_sha256_old": hashlib.sha256(json.dumps(specs_old, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "tool_spec_sha256_new": hashlib.sha256(json.dumps(specs_new, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
        "http_retries_total": retries_sum,
        "result_kind": "tool_ab_d9",
        "note": args.note or "Tool backend ablation: identical quick/skill prompts, only MCP checkout differs.",
        "response_texts_sha256": compute_response_texts_sha256(runs),
    }
    full = {
        "version": args.version_label,
        "mode": "real_openai_mcp_generation",
        "tools_enabled": True,
        "result_kind": "tool_ab_d9",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": config,
        "cases": cases,
        "repo_verification": {k: v for k, v in repo_lookup.items() if k.lower() in {c.lower() for run in runs for c in run["cited_repos"]}},
        "summary": summarize_tool_arms(cases, runs, cond_names),
        "runs": runs,
    }
    _write_atomic(out_path, full)
    if partial_path.exists():
        partial_path.unlink()
    print(f"Wrote {out_path} ({len(runs)} runs)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--old-root", default="", help="Checkout path for old MCP tool backend (required for generation)")
    ap.add_argument("--new-root", default=str(ROOT), help="Checkout path for new MCP tool backend (default: this repo)")
    ap.add_argument("--cases", default=str(ROOT / "evals" / "quick_holdout_cases.json"), help="Cases JSON (default: D-9 6 frozen cases)")
    ap.add_argument("--out", required=True, help="Output results JSON path")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--limit-cases", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--model", default="k2d8-preview")
    ap.add_argument("--api-key-env", default="KIMI_API_KEY")
    ap.add_argument("--shuffle-seed", type=int, default=20261230)
    ap.add_argument("--version-label", default="1.3.17", help="Backend label recorded in output JSON")
    ap.add_argument("--note", default="")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--rescore", action="store_true", help="Offline rescore --out from frozen response_text; no model calls")
    args = ap.parse_args(argv)

    if args.rescore:
        data = rescore_d9_file(Path(args.out))
        print(f"OK rescored {len(data['runs'])} runs; unreviewed={sum(len(r['unreviewed_usable_repos']) for r in data['runs'])}")
        return 0
    if not args.old_root:
        raise SystemExit("--old-root is required for generation runs (or pass --rescore)")
    return run_generation(args)


if __name__ == "__main__":
    sys.exit(main())
