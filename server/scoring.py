"""Six-dimension scoring, modifiability gate, verdict engine, and verdict.md export/recheck."""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

from server.providers.licenses import assess_license

VERDICT_JSON_BEGIN = "<!-- RBB:VERDICT:JSON:BEGIN"
VERDICT_JSON_END = "RBB:VERDICT:JSON:END -->"
PLUGIN_KEYWORDS = frozenset({"plugin", "plugins", "extension", "extensions", "addon", "theme", "sdk", "hooks"})
FIT_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "to",
        "a",
        "an",
        "of",
        "in",
        "on",
        "is",
        "are",
        "be",
        "by",
        "as",
        "or",
        "my",
        "me",
        "make",
        "build",
        "create",
        "write",
        "tool",
        "app",
        "want",
        "need",
        "help",
    }
)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _days_since(iso_ts: Any, now: dt.datetime | None = None) -> int | None:
    if not isinstance(iso_ts, str) or not iso_ts or iso_ts == "unavailable":
        return None
    try:
        parsed = dt.datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        ref = now or dt.datetime.now(dt.timezone.utc)
        return max(0, (ref - parsed).days)
    except ValueError:
        return None


def _score_license(lic_raw: Any) -> tuple[int | str, str, str]:
    """Score license on 0..2 scale with explicit NOASSERTION & AGPL handling."""
    if lic_raw == "unavailable":
        return "unavailable", "unavailable", "license=unavailable"
    assessment = assess_license(str(lic_raw) if lic_raw is not None else None)
    if assessment.spdx == "NOASSERTION":
        return 0, "NOASSERTION", "NOASSERTION（GitHub 未自动识别，需人工核对 LICENSE 文件）"
    if assessment.spdx.upper().startswith("AGPL"):
        return (
            1,
            assessment.spdx,
            f"{assessment.spdx} (network-copyleft): Network copyleft — verify compatibility with intended use.",
        )
    return assessment.score, assessment.spdx, f"{assessment.spdx} ({assessment.category}): {assessment.obligation}"


def _split_need_terms(need: str) -> tuple[set[str], set[str]]:
    """Extract stopword-filtered lowercase ASCII tokens and CJK 2-char bigrams."""
    ascii_terms = {
        t.lower()
        for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]{1,}", need)
        if t.lower() not in FIT_STOPWORDS
    }
    cjk_terms: set[str] = set()
    for seg in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+", need):
        if len(seg) == 1:
            cjk_terms.add(seg)
        else:
            cjk_terms.update(seg[i : i + 2] for i in range(len(seg) - 1))
    return ascii_terms, cjk_terms


def _extract_need_terms(need: str) -> set[str]:
    """Extract lowercase ASCII tokens (excluding stopwords) and CJK 2-char bigrams."""
    ascii_terms, cjk_terms = _split_need_terms(need)
    return ascii_terms | cjk_terms


def _score_fit(need: str, haystack: str) -> tuple[int | str, str]:
    """Score requirement fit on 0..2 scale; return 'unavailable' for unverified CJK->ASCII queries."""
    cleaned_need = need.strip()
    if not cleaned_need:
        return 1, "no need keywords supplied; baseline fit=1"

    ascii_terms, cjk_terms = _split_need_terms(cleaned_need)
    need_has_cjk = bool(_CJK_RE.search(cleaned_need))
    haystack_low = haystack.lower()
    haystack_has_cjk = bool(_CJK_RE.search(haystack_low))

    ascii_hits = [
        t for t in sorted(ascii_terms)
        if re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", haystack_low)
    ]
    cjk_hits = [t for t in sorted(cjk_terms) if t in haystack_low]
    hits = sorted(set(ascii_hits) | set(cjk_hits))

    if need_has_cjk and not haystack_has_cjk:
        if not hits:
            return (
                "unavailable",
                "unavailable: 中文需求对比纯英文仓库，无法自动判定匹配度",
            )
        ratio = len(ascii_hits) / len(ascii_terms)
        fit = 2 if ratio >= 0.5 else 1
        return fit, f"matched {len(ascii_hits)}/{len(ascii_terms)} ASCII terms ({', '.join(ascii_hits)})"

    total_terms = len(ascii_terms) + len(cjk_terms)
    if total_terms == 0:
        return 0, "matched 0/0 meaningful terms (stopwords only)"

    ratio = len(hits) / total_terms
    fit = 2 if ratio >= 0.5 else (1 if hits else 0)
    return fit, f"matched {len(hits)}/{total_terms} terms ({', '.join(hits) or 'none'})"


def score_candidate(
    raw: dict[str, Any],
    *,
    need: str = "",
    gate_override: str | None = None,
    audit_gate: str | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Score one repository candidate across 6 dimensions (0..2 each) without inventing data."""
    repo = str(raw.get("repo") or "").strip()
    url = str(raw.get("url") or (f"https://github.com/{repo}" if repo else "https://github.com"))
    stars = raw.get("stars", "unavailable")
    pushed_at = raw.get("pushed_at", "unavailable")
    open_issues = raw.get("open_issues", "unavailable")
    prs_welcome = raw.get("prs_welcome", "unavailable")
    has_contributing = raw.get("has_contributing", "unavailable")
    archived = bool(raw.get("archived", False))
    topics = [str(t).lower() for t in (raw.get("topics") or [])]
    description = str(raw.get("description") or "")

    evidence: dict[str, str] = {}

    # 1. Activity (0..2)
    days = _days_since(pushed_at, now=now)
    if archived:
        activity: int | str = 0
        evidence["activity"] = f"archived=true, pushed_at={pushed_at}"
    elif days is None:
        activity = "unavailable"
        evidence["activity"] = "pushed_at=unavailable"
    elif days <= 90:
        activity = 2
        evidence["activity"] = f"pushed_at={pushed_at} ({days}d ago)"
    elif days <= 365:
        activity = 1
        evidence["activity"] = f"pushed_at={pushed_at} ({days}d ago)"
    else:
        activity = 0
        evidence["activity"] = f"pushed_at={pushed_at} ({days}d ago, stalled)"

    # 2. Responsiveness (0..2)
    if archived:
        responsiveness: int | str = 0
        evidence["responsiveness"] = "archived repository"
    elif prs_welcome is True and activity == 2:
        responsiveness = 2
        evidence["responsiveness"] = "active + PR-welcome labels present"
    elif isinstance(open_issues, int) and days is not None:
        responsiveness = 1 if days <= 180 else 0
        evidence["responsiveness"] = f"open_issues={open_issues}, pushed={days}d ago"
    else:
        responsiveness = "unavailable"
        evidence["responsiveness"] = "issue/PR responsiveness signals unavailable"

    # 3. License (0..2)
    lic_score, lic_label, lic_ev = _score_license(raw.get("license"))
    evidence["license"] = lic_ev

    # 4. Contribution friendliness (0..2)
    if archived:
        contribution: int | str = 0
        evidence["contribution"] = "archived=true"
    elif has_contributing is True and prs_welcome is True:
        contribution = 2
        evidence["contribution"] = "CONTRIBUTING present + PR-welcome labels"
    elif has_contributing is True or prs_welcome is True:
        contribution = 1
        evidence["contribution"] = f"has_contributing={has_contributing}, prs_welcome={prs_welcome}"
    elif has_contributing == "unavailable" and prs_welcome == "unavailable":
        contribution = "unavailable"
        evidence["contribution"] = "community profile & labels unavailable"
    else:
        contribution = 0
        evidence["contribution"] = "no CONTRIBUTING or PR-welcome signals found"

    # 5. Requirement fit (0..2)
    haystack = f"{repo} {description} {' '.join(topics)}".lower()
    fit, fit_ev = _score_fit(need, haystack)
    evidence["fit"] = fit_ev

    # 6. Code quality proxy (0..2) — marked conservative unless inspected
    if isinstance(stars, int) and days is not None:
        quality: int | str = 2 if (stars >= 200 and not archived and days <= 180) else 1
        evidence["quality"] = f"stars={stars}, active={days <= 180} (inspect tests/code before final Join)"
    else:
        quality = "unavailable"
        evidence["quality"] = "stars/activity unavailable"

    # Modifiability gate (NEVER guess green/yellow from stars or pushed_at)
    supplied_gate = (
        gate_override
        or audit_gate
        or raw.get("audit_gate")
        or raw.get("modifiability_gate")
    )
    if supplied_gate in {"green", "yellow", "red", "unavailable"}:
        gate = str(supplied_gate)
        if gate == "unavailable":
            evidence["gate"] = "code not inspected yet; run rbb_audit or inspect locally before Join"
        else:
            evidence["gate"] = f"modifiability audit gate={gate}"
    elif archived:
        gate = "red"
        evidence["gate"] = "archived=true (read-only / unmaintained -> red)"
    else:
        gate = "unavailable"
        evidence["gate"] = "code not inspected yet; run rbb_audit or inspect locally before Join"

    return {
        "repo": repo,
        "url": url,
        "stars": stars if isinstance(stars, int) else "unavailable",
        "pushed_at": pushed_at if (isinstance(pushed_at, str) and pushed_at) else "unavailable",
        "license": lic_label,
        "open_issues": open_issues if isinstance(open_issues, int) else "unavailable",
        "prs_welcome": prs_welcome if isinstance(prs_welcome, bool) else "unavailable",
        "scores": {
            "activity": activity,
            "responsiveness": responsiveness,
            "license": lic_score,
            "contribution": contribution,
            "fit": fit,
            "quality": quality,
        },
        "gate": gate,
        "evidence": evidence,
    }


def _numeric_total(scores: dict[str, Any]) -> int:
    return sum(v for v in scores.values() if isinstance(v, int))


def _has_plugin_hint(candidate: dict[str, Any]) -> bool:
    if candidate.get("has_plugin_seam") is True:
        return True
    blob = " ".join(
        [
            str(candidate.get("repo", "")),
            str(candidate.get("description", "")),
            " ".join(str(t) for t in (candidate.get("topics") or [])),
            str(candidate.get("evidence", {}).get("fit", "")),
            str(candidate.get("evidence", {}).get("quality", "")),
        ]
    ).lower()
    return any(kw in blob for kw in PLUGIN_KEYWORDS)


def _warnings_indicate_failure(warnings: list[str] | None) -> bool:
    if not warnings:
        return False
    failure_markers = (
        "rate_limited",
        "rate limit",
        "network_error",
        "unavailable",
        "offline",
        "failed",
        "fail",
        "error",
        "timeout",
        "http_",
        "403",
        "429",
        "round1:github",
    )
    for warning in warnings:
        low = str(warning).lower()
        if any(marker in low for marker in failure_markers):
            return True
    return False


def _candidate_rank_key(cand: dict[str, Any]) -> tuple[int, int, int, int, int, int]:
    scores = cand.get("scores") or {}
    lic_val = scores.get("license")
    fit_val = scores.get("fit")
    lic_ok = 1 if (isinstance(lic_val, int) and not isinstance(lic_val, bool) and lic_val >= 1) else 0
    if isinstance(fit_val, int) and not isinstance(fit_val, bool) and fit_val >= 1:
        fit_tier = 2
    elif fit_val == "unavailable":
        fit_tier = 1
    else:
        fit_tier = 0
    fit_num = fit_val if (isinstance(fit_val, int) and not isinstance(fit_val, bool)) else -1
    gate_rank = {"green": 3, "yellow": 2, "unavailable": 1, "red": 0}.get(str(cand.get("gate")), 0)
    stars_val = cand.get("stars") if (isinstance(cand.get("stars"), int) and not isinstance(cand.get("stars"), bool)) else -1
    return (lic_ok, fit_tier, fit_num, gate_rank, _numeric_total(scores), stars_val)


def decide_verdict(
    candidates: list[dict[str, Any]],
    *,
    need: str = "",
    search_complete: bool | None = None,
    search_failed: bool = False,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Apply SKILL.md verdict table strictly: Join (green only) → Extend → Fork → Build / Unverified."""
    has_failure_warnings = _warnings_indicate_failure(warnings)
    has_failure = bool(search_failed or has_failure_warnings)
    if not candidates:
        if search_complete is True and not has_failure:
            return {
                "verdict": "Build",
                "reason": "不可复用原因 / Not reusable because: no matching public repository verified.",
                "next_action": {
                    "kind": "build_brief",
                    "text": f"Search returned 0 matches for '{need or '<need>'}'; document non-reusability reason and reuse permissive libraries where possible.",
                },
            }
        reason = (
            "检索失败、受限或离线，无法核实公开仓库，请按人工检索清单核查。"
            if has_failure
            else "尚未完成全部三轮检索（search_complete=false），无法确认不存在可复用公开仓库，请完成检索或按人工检索清单核查。"
        )
        return {
            "verdict": "Unverified",
            "reason": reason,
            "next_action": {
                "kind": "manual_checklist",
                "text": f"Run manual 3-round search checklist for: {need or '<need>'} before scaffolding.",
            },
        }

    if search_complete is False:
        has_failure = True

    ranked = sorted(candidates, key=_candidate_rank_key, reverse=True)
    best = ranked[0]
    scores = best.get("scores") or {}
    total = _numeric_total(scores)
    lic_score = scores.get("license")
    fit_score = scores.get("fit")
    lic_ok = isinstance(lic_score, int) and lic_score >= 1
    fit_ok = isinstance(fit_score, int) and fit_score >= 1
    gate = str(best.get("gate") or "unavailable")
    repo = best.get("repo", "unknown/repo")

    if not lic_ok:
        if has_failure:
            return {
                "verdict": "Unverified",
                "reason": (
                    f"检索存在失败或受限轮次，未完成的轮次可能包含许可兼容的上游仓库"
                    f"（当前候选 {repo} 许可为 {best.get('license')}），请先完成人工核查。"
                ),
                "next_action": {
                    "kind": "manual_checklist",
                    "text": f"Complete failed search rounds / manual checklist for '{need or '<need>'}' before Build.",
                },
            }
        return {
            "verdict": "Build",
            "reason": (
                f"不可复用原因 / Not reusable because: license blocks all candidates "
                f"(top candidate {repo}: license={best.get('license')}, gate={gate})."
            ),
            "next_action": {
                "kind": "build_brief",
                "text": "Document non-reusability reason first, then reuse permissive libraries where possible.",
            },
        }

    has_unverified_fit = fit_score == "unavailable" or any(
        isinstance((c.get("scores") or {}).get("fit"), str)
        and (c.get("scores") or {}).get("fit") == "unavailable"
        and isinstance((c.get("scores") or {}).get("license"), int)
        and (c.get("scores") or {}).get("license") >= 1
        for c in ranked
    )

    if not fit_ok:
        if has_failure:
            return {
                "verdict": "Unverified",
                "reason": (
                    f"检索存在失败或受限轮次，未能覆盖全部搜索范围（当前候选 {repo} fit={fit_score}），"
                    "请先完成检索或人工核查，不得直接判 Build。"
                ),
                "next_action": {
                    "kind": "manual_checklist",
                    "text": f"Complete failed search rounds / manual checklist for '{need or '<need>'}' before Build.",
                },
            }
        if has_unverified_fit:
            return {
                "verdict": "Unverified",
                "reason": (
                    f"{repo} 的跨语言需求匹配度无法自动判定（fit=unavailable），"
                    "请人工核对仓库内容后再决定复用或新建。"
                ),
                "next_action": {
                    "kind": "manual_checklist",
                    "text": f"Manually inspect {repo} against '{need or '<need>'}' before deciding Build vs Reuse.",
                },
            }
        return {
            "verdict": "Build",
            "reason": (
                f"不可复用原因 / Not reusable because: requirement mismatch / incompatible direction "
                f"(top candidate {repo}: fit=0 for '{need or '<need>'}')."
            ),
            "next_action": {
                "kind": "build_brief",
                "text": "Document requirement mismatch first, then reuse permissive libraries where possible.",
            },
        }

    # Join: total >= 8, license >= 1, fit >= 1, modifiability green ONLY.
    if gate == "green" and total >= 8:
        return {
            "verdict": "Join",
            "reason": f"{repo} scores {total}/12 with license score {lic_score} and modifiability gate=green; contribute upstream.",
            "next_action": {
                "kind": "issue_draft",
                "text": (
                    f"Read {repo} CONTRIBUTING.md, then open an issue proposing the incremental change "
                    f"for '{need or 'the requested feature'}' on a short-lived feat/ branch."
                ),
            },
        }

    # Never emit Join/Extend/Fork when code has not been inspected yet.
    if gate == "unavailable":
        return {
            "verdict": "Unverified",
            "reason": (
                f"{repo} scores {total}/12 with license={best.get('license')}, but modifiability gate is unavailable "
                "(code not inspected yet); run rbb_audit or inspect locally before deciding Join/Extend/Fork."
            ),
            "next_action": {
                "kind": "run_audit",
                "text": f"Run rbb_audit (or inspect {repo} locally) to verify code modifiability before Join/Extend/Fork.",
            },
        }

    # Red gate with license >= 1 -> Fork (never Join or Extend).
    if gate == "red":
        return {
            "verdict": "Fork",
            "reason": (
                f"{repo} allows reuse (license={best.get('license')}), but modifiability gate=red "
                f"(score={total}/12); fork, keep upstream remote, and PR targeted improvements back."
            ),
            "next_action": {
                "kind": "fork_plan",
                "text": f"Fork {repo}, keep upstream remote, apply minimal targeted patch with tests, and PR back.",
            },
        }

    # Extend: yellow gate (never Join, even at 12/12!) OR total 6..7 with plugin seam.
    if gate == "yellow" or (6 <= total <= 7 and _has_plugin_hint(best)):
        return {
            "verdict": "Extend",
            "reason": (
                f"{repo} scores {total}/12 (gate={gate}); do not modify core internals — "
                "extend behind a stable seam and thin adapter."
            ),
            "next_action": {
                "kind": "adapter_plan",
                "text": (
                    f"Identify the official extension/public API seam of {repo} and isolate calls "
                    "behind one thin adapter (<=150 lines) with contract tests."
                ),
            },
        }

    # Fork: score <= 5 or 6..7 without plugin seam.
    return {
        "verdict": "Fork",
        "reason": (
            f"{repo} allows reuse (license={best.get('license')}), but score={total}/12 and gate={gate} "
            "do not qualify for Join/Extend; fork, sync upstream, and PR improvements back."
        ),
        "next_action": {
            "kind": "fork_plan",
            "text": f"Fork {repo}, keep upstream remote, apply minimal targeted patch with tests, and PR back.",
        },
    }


def build_verdict_record(
    *,
    need: str,
    queries: list[str],
    candidates: list[dict[str, Any]],
    generated_at: str | None = None,
    search_complete: bool | None = None,
    search_failed: bool = False,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    decision = decide_verdict(
        candidates,
        need=need,
        search_complete=search_complete,
        search_failed=search_failed,
        warnings=warnings,
    )
    return {
        "version": 1,
        "need": need.strip() or "(unspecified need)",
        "queries": list(queries),
        "generated_at": generated_at or _now_iso(),
        "candidates": candidates,
        "verdict": decision["verdict"],
        "reason": decision["reason"],
        "next_action": decision["next_action"],
    }


def export_verdict_markdown(record: dict[str, Any]) -> str:
    lines = [
        f"# Reuse-Before-Build Verdict: {record['verdict']}",
        "",
        f"- **Need**: {record['need']}",
        f"- **Generated at**: {record['generated_at']}",
        f"- **Queries**: {', '.join(record.get('queries') or []) or '(none)'}",
        "",
        "## What I found",
        "",
        "| Repo | Stars | Last push | License | Gate | Total |",
        "|---|---:|---|---|---|---:|",
    ]
    for cand in record.get("candidates") or []:
        total = _numeric_total(cand.get("scores") or {})
        lines.append(
            f"| [{cand['repo']}]({cand['url']}) | {cand['stars']} | {cand['pushed_at']} "
            f"| {cand['license']} | {cand['gate']} | {total}/12 |"
        )
    lines.extend(
        [
            "",
            "## Verdict & Reason",
            "",
            f"**{record['verdict']}** — {record['reason']}",
            "",
            "## Next Action",
            "",
            f"- `{record['next_action']['kind']}`: {record['next_action']['text']}",
            "",
            VERDICT_JSON_BEGIN,
            json.dumps(record, ensure_ascii=False, indent=2),
            VERDICT_JSON_END,
            "",
        ]
    )
    return "\n".join(lines)


def extract_verdict_from_markdown(markdown: str) -> dict[str, Any] | None:
    pattern = re.compile(
        re.escape(VERDICT_JSON_BEGIN) + r"\s*(.*?)\s*" + re.escape(VERDICT_JSON_END),
        re.DOTALL,
    )
    match = pattern.search(markdown)
    if not match:
        match = re.search(
            r"<!--\s*RBB:VERDICT:JSON(?!:BEGIN)\s*([\s\S]*?)\s*-->",
            markdown,
        )
    if not match:
        return None
    try:
        parsed = json.loads(match.group(1))
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _is_unavailable_fresh_meta(fresh: dict[str, Any] | None) -> bool:
    if not fresh or not isinstance(fresh, dict):
        return True
    if fresh.get("error"):
        return True
    return all(fresh.get(f) in (None, "", "unavailable") for f in ("pushed_at", "license", "stars"))


def _was_archived(old: dict[str, Any]) -> bool:
    if "archived" in old:
        return bool(old.get("archived"))
    ev = old.get("evidence") or {}
    return any(
        "archived=true" in str(ev.get(key) or "").lower()
        for key in ("activity", "contribution", "gate")
    )


def check_verdict_staleness(
    record: dict[str, Any],
    fresh_by_repo: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compare a previously exported verdict against newly fetched repository metadata."""
    changes: list[dict[str, Any]] = []
    for old in record.get("candidates") or []:
        repo = old.get("repo", "")
        fresh = fresh_by_repo.get(repo)
        if _is_unavailable_fresh_meta(fresh):
            reason_msg = (
                str(fresh.get("error"))
                if isinstance(fresh, dict) and fresh.get("error")
                else "fresh metadata unavailable"
            )
            changes.append(
                {
                    "repo": repo,
                    "status": "unavailable",
                    "diff": [reason_msg],
                    "reason": reason_msg,
                }
            )
            continue
        assert fresh is not None
        diffs: list[str] = []
        for field in ("pushed_at", "license", "stars"):
            fresh_val = fresh.get(field)
            if fresh_val in (None, "", "unavailable"):
                continue
            if old.get(field) != fresh_val:
                diffs.append(f"{field}: {old.get(field)} -> {fresh_val}")
        if "archived" in fresh:
            before_archived = _was_archived(old)
            after_archived = bool(fresh.get("archived"))
            if before_archived != after_archived:
                diffs.append(f"archived: {before_archived} -> {after_archived}")
        changes.append(
            {
                "repo": repo,
                "status": "stale" if diffs else "current",
                "diff": diffs,
                "reason": "; ".join(diffs) if diffs else "current",
            }
        )
    any_stale = any(item["status"] == "stale" for item in changes)
    any_unavailable = any(item["status"] == "unavailable" for item in changes)
    return {"stale": any_stale, "unavailable": any_unavailable, "candidates": changes}
