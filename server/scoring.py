"""Six-dimension scoring, modifiability gate, verdict engine, and verdict.md export/recheck."""

from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
from typing import Any

from server.providers.licenses import assess_license

VERDICT_JSON_BEGIN = "<!-- RBB:VERDICT:JSON:BEGIN"
VERDICT_JSON_END = "RBB:VERDICT:JSON:END -->"
PLUGIN_KEYWORDS = frozenset({"plugin", "plugins", "extension", "extensions", "addon", "theme", "sdk", "hooks"})
_PLUGIN_KW_RE = re.compile(r"\b(?:plugin|plugins|extension|extensions|addon|theme|sdk|hooks)\b", re.IGNORECASE)
_REPO_SLUG_RE = re.compile(r"^(?!\.\.?/)[A-Za-z0-9][A-Za-z0-9._-]*/(?!\.\.?\Z)[A-Za-z0-9._-]+\Z")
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
_CJK_CHAR_RE = _CJK_RE


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _safe_http_url(raw_url: Any, repo: str = "") -> str:
    candidate = str(raw_url).strip() if isinstance(raw_url, str) else ""
    if candidate and not re.search(r"[\s\x00-\x1f\x7f]", candidate):
        parsed = urllib.parse.urlparse(candidate)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            return candidate.replace("(", "%28").replace(")", "%29")
    if isinstance(repo, str) and _REPO_SLUG_RE.match(repo):
        return f"https://github.com/{repo}"
    return "https://github.com"


def _sanitize_md_text(val: Any) -> str:
    s = "" if val is None else str(val)
    return re.sub(r"[\r\n]+", " ", s).replace("<!--", "&lt;!--").replace("-->", "--&gt;").strip()


def _sanitize_md_cell(val: Any) -> str:
    return _sanitize_md_text(val).replace("|", "\\|")


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _days_since(iso_ts: Any, now: dt.datetime | None = None) -> int | None:
    if not isinstance(iso_ts, str):
        return None
    cleaned = iso_ts.strip()
    if not cleaned or cleaned == "unavailable":
        return None
    if cleaned.endswith(("Z", "z")):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(cleaned)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        ref = now or dt.datetime.now(dt.timezone.utc)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=dt.timezone.utc)
        return max(0, (ref - parsed).days)
    except (ValueError, TypeError):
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


def _score_fit(need: Any, haystack: str) -> tuple[int | str, str]:
    """Score requirement fit on 0..2 scale; return 'unavailable' for unverified CJK->ASCII queries."""
    cleaned_need = need.strip() if isinstance(need, str) else ""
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
    if not isinstance(raw, dict):
        raw = {}
    repo = str(raw.get("repo") or "").strip()
    url = _safe_http_url(raw.get("url"), repo)
    stars = raw.get("stars", "unavailable")
    pushed_at = raw.get("pushed_at", "unavailable")
    open_issues = raw.get("open_issues", "unavailable")
    prs_welcome = raw.get("prs_welcome", "unavailable")
    has_contributing = raw.get("has_contributing", "unavailable")
    archived = raw.get("archived") is True
    raw_topics = raw.get("topics")
    topics = (
        [str(t).lower() for t in raw_topics if t is not None]
        if isinstance(raw_topics, (list, tuple, set))
        else []
    )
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
    elif _is_int(open_issues) and days is not None:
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
    elif not isinstance(has_contributing, bool) and not isinstance(prs_welcome, bool):
        contribution = "unavailable"
        evidence["contribution"] = "community profile & labels unavailable"
    else:
        contribution = 0
        evidence["contribution"] = "no CONTRIBUTING or PR-welcome signals found"

    # 5. Requirement fit (0..2)
    haystack = f"{repo} {description} {' '.join(topics)}".lower()
    fit, fit_ev = _score_fit(need, haystack)
    evidence["fit"] = fit_ev

    if raw.get("has_plugin_seam") is True or _PLUGIN_KW_RE.search(haystack):
        evidence["extension_seam"] = "plugin/extension seam detected"

    # 6. Code quality proxy (0..2) — marked conservative unless inspected
    if _is_int(stars) and days is not None:
        quality: int | str = 2 if (stars >= 200 and not archived and days <= 180) else 1
        evidence["quality"] = f"stars={stars}, active={days <= 180} (inspect tests/code before final Join)"
    else:
        quality = "unavailable"
        evidence["quality"] = "stars/activity unavailable"

    # Modifiability gate (NEVER guess green/yellow from stars or pushed_at)
    explicit_override = (
        gate_override.strip().lower()
        if isinstance(gate_override, str) and gate_override.strip()
        else None
    )
    fallback_gate = audit_gate or raw.get("audit_gate") or raw.get("modifiability_gate")
    fallback_gate_norm = (
        fallback_gate.strip().lower()
        if isinstance(fallback_gate, str) and fallback_gate.strip()
        else None
    )
    if explicit_override in {"green", "yellow", "red", "unavailable"}:
        gate = explicit_override
        if gate == "unavailable":
            evidence["gate"] = "code not inspected yet; run rbb_audit or inspect locally before Join"
        else:
            evidence["gate"] = f"modifiability audit gate={gate}"
    elif archived:
        gate = "red"
        evidence["gate"] = "archived=true (read-only / unmaintained -> red)"
    elif fallback_gate_norm in {"green", "yellow", "red", "unavailable"}:
        gate = fallback_gate_norm
        if gate == "unavailable":
            evidence["gate"] = "code not inspected yet; run rbb_audit or inspect locally before Join"
        else:
            evidence["gate"] = f"modifiability audit gate={gate}"
    else:
        gate = "unavailable"
        evidence["gate"] = "code not inspected yet; run rbb_audit or inspect locally before Join"

    return {
        "repo": repo,
        "url": url,
        "stars": stars if _is_int(stars) else "unavailable",
        "pushed_at": pushed_at if (isinstance(pushed_at, str) and pushed_at) else "unavailable",
        "license": lic_label,
        "open_issues": open_issues if _is_int(open_issues) else "unavailable",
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
    return sum(v for v in scores.values() if _is_int(v))


def _has_plugin_hint(candidate: dict[str, Any]) -> bool:
    if not isinstance(candidate, dict):
        return False
    if candidate.get("has_plugin_seam") is True:
        return True
    ev = candidate.get("evidence")
    ev_dict = ev if isinstance(ev, dict) else {}
    if ev_dict.get("extension_seam"):
        return True
    raw_topics = candidate.get("topics")
    topics_str = (
        " ".join(str(t) for t in raw_topics if t is not None)
        if isinstance(raw_topics, (list, tuple, set))
        else ""
    )
    blob = " ".join(
        [
            str(candidate.get("repo", "")),
            str(candidate.get("description", "")),
            topics_str,
            str(ev_dict.get("fit", "")),
            str(ev_dict.get("quality", "")),
        ]
    )
    return bool(_PLUGIN_KW_RE.search(blob))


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


def _effective_verdict_tier(cand: dict[str, Any], total: int) -> int:
    """Rank eligible candidates by actionable verdict tier: Join > Extend > Unverified > Fork."""
    gate = str(cand.get("gate") or "unavailable").strip().lower()
    if gate == "green" and total >= 8:
        return 4
    if gate == "yellow" or (gate == "green" and 6 <= total <= 7 and _has_plugin_hint(cand)):
        return 3
    if gate not in {"green", "yellow", "red"}:
        return 2
    return 1


def _candidate_rank_key(cand: dict[str, Any]) -> tuple[int, int, int, int, int, int, int]:
    scores = cand.get("scores") or {}
    lic_val = scores.get("license")
    fit_val = scores.get("fit")
    if _is_int(lic_val) and lic_val >= 1:
        lic_tier = 2
    elif lic_val == "unavailable":
        lic_tier = 1
    else:
        lic_tier = 0
    if _is_int(fit_val) and fit_val >= 1:
        fit_tier = 2
    elif fit_val == "unavailable":
        fit_tier = 1
    else:
        fit_tier = 0
    total = _numeric_total(scores)
    verdict_tier = _effective_verdict_tier(cand, total) if (lic_tier == 2 and fit_tier == 2) else 0
    fit_num = fit_val if _is_int(fit_val) else -1
    gate_norm = str(cand.get("gate") or "unavailable").strip().lower()
    gate_rank = {"green": 3, "yellow": 2, "unavailable": 1, "red": 0}.get(gate_norm, 0)
    stars_val = cand.get("stars") if _is_int(cand.get("stars")) else -1
    return (lic_tier, fit_tier, verdict_tier, total, fit_num, gate_rank, stars_val)


def decide_verdict(
    candidates: list[dict[str, Any]],
    *,
    need: str = "",
    search_complete: bool | None = None,
    search_failed: bool = False,
    warnings: list[str] | None = None,
    has_ecosystem_hits: bool | None = None,
) -> dict[str, Any]:
    """Apply SKILL.md verdict table strictly: Join (green only) → Extend → Fork → Build / Unverified."""
    has_failure_warnings = _warnings_indicate_failure(warnings)
    has_failure = bool(search_failed or has_failure_warnings)
    need_str = need.strip() if isinstance(need, str) else ""
    _is_cjk_need = bool(_CJK_CHAR_RE.search(need_str))
    _is_long_sentence = len(need_str.split()) > 6
    if has_ecosystem_hits is None:
        _has_ecosystem = any(
            isinstance(c, dict) and (
                c.get("has_ecosystem_hits") is True
                or str(c.get("source") or c.get("origin") or "").strip().lower() in {"npm", "pypi", "crates", "crates.io"}
            )
            for c in candidates
        )
    else:
        _has_ecosystem = bool(has_ecosystem_hits)
    _needs_manual_verification = _has_ecosystem or _is_cjk_need or _is_long_sentence

    unverified_causes: list[str] = []
    if _has_ecosystem:
        unverified_causes.append("Round 2 生态包库（npm/PyPI/crates.io）已有命中结果")
    if _is_cjk_need:
        unverified_causes.append("中文需求在英文仓库检索中可能漏检")
    if _is_long_sentence:
        unverified_causes.append("需求为超过 6 个词的长句描述，直接检索易出现召回偏差")
    cause_summary = "；".join(unverified_causes)

    if not candidates:
        if search_complete is True and not has_failure:
            if _needs_manual_verification:
                return {
                    "verdict": "Unverified",
                    "reason": (
                        f"GitHub 候选为空，但存在未覆盖信号（{cause_summary}），"
                        "不能直接判 Build；请改用 2–4 个精炼英文关键词重试并按人工检索清单核查。"
                    ),
                    "next_action": {
                        "kind": "manual_checklist",
                        "text": (
                            f"Use 2-4 concise English keywords and run the manual 3-round search checklist "
                            f"for '{need_str or '<need>'}' before scaffolding."
                        ),
                    },
                }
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

    if search_complete is not True:
        has_failure = True

    ranked = sorted(candidates, key=_candidate_rank_key, reverse=True)
    best = ranked[0]
    scores = best.get("scores") or {}
    total = _numeric_total(scores)
    lic_score = scores.get("license")
    fit_score = scores.get("fit")
    lic_ok = _is_int(lic_score) and lic_score >= 1
    fit_ok = _is_int(fit_score) and fit_score >= 1
    gate = str(best.get("gate") or "unavailable").strip().lower()
    repo = best.get("repo", "unknown/repo")

    has_unverified_license = lic_score == "unavailable" or any(
        (c.get("scores") or {}).get("license") == "unavailable"
        for c in ranked
    )

    if not lic_ok:
        if has_failure or has_unverified_license:
            return {
                "verdict": "Unverified",
                "reason": (
                    f"候选仓库许可信息未核实或检索存在受限轮次"
                    f"（当前候选 {repo} 许可为 {best.get('license')}），请先完成人工核查。"
                ),
                "next_action": {
                    "kind": "manual_checklist",
                    "text": f"Verify license / complete search checklist for '{need or '<need>'}' before Build.",
                },
            }
        if _needs_manual_verification:
            return {
                "verdict": "Unverified",
                "reason": (
                    f"当前候选 {repo} 许可不可复用（license={best.get('license')}, gate={gate}），"
                    f"但存在未覆盖信号（{cause_summary}），不能直接判 Build；"
                    "请改用 2–4 个精炼英文关键词重试并按人工检索清单核查更多宽松许可项目。"
                ),
                "next_action": {
                    "kind": "manual_checklist",
                    "text": (
                        f"Use 2-4 concise English keywords and run the manual 3-round search checklist "
                        f"for '{need_str or '<need>'}' to check permissive-licensed alternatives before Build."
                    ),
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
        and _is_int((c.get("scores") or {}).get("license"))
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
        if _needs_manual_verification:
            return {
                "verdict": "Unverified",
                "reason": (
                    f"当前候选 {repo} 需求匹配度不足（fit={fit_score}），"
                    f"但存在未覆盖信号（{cause_summary}），不能直接判 Build；"
                    "请改用 2–4 个精炼英文关键词重试并按人工检索清单核查。"
                ),
                "next_action": {
                    "kind": "manual_checklist",
                    "text": (
                        f"Use 2-4 concise English keywords and run the manual 3-round search checklist "
                        f"for '{need_str or '<need>'}' before deciding Build."
                    ),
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

    # Never emit Join/Extend/Fork when code has not been inspected yet or gate is unrecognized.
    if gate not in {"green", "yellow", "red"}:
        return {
            "verdict": "Unverified",
            "reason": (
                f"{repo} scores {total}/12 with license={best.get('license')}, but modifiability gate is {gate} "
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
    has_ecosystem_hits: bool | None = None,
) -> dict[str, Any]:
    need_str = need.strip() if isinstance(need, str) else ""
    safe_queries = (
        [str(q) for q in queries if q is not None]
        if isinstance(queries, (list, tuple, set))
        else []
    )
    decision = decide_verdict(
        candidates,
        need=need_str,
        search_complete=search_complete,
        search_failed=search_failed,
        warnings=warnings,
        has_ecosystem_hits=has_ecosystem_hits,
    )
    return {
        "version": 1,
        "need": need_str or "(unspecified need)",
        "queries": safe_queries,
        "generated_at": generated_at or _now_iso(),
        "candidates": candidates,
        "verdict": decision["verdict"],
        "reason": decision["reason"],
        "next_action": decision["next_action"],
    }


def export_verdict_markdown(record: dict[str, Any]) -> str:
    rec = record if isinstance(record, dict) else {}
    verdict = _sanitize_md_text(rec.get("verdict") or "Unverified")
    need = _sanitize_md_text(rec.get("need") or "(unspecified need)")
    generated_at = _sanitize_md_text(rec.get("generated_at") or "unavailable")
    raw_queries = rec.get("queries")
    queries_text = (
        ", ".join(_sanitize_md_text(q) for q in raw_queries if q)
        if isinstance(raw_queries, (list, tuple))
        else ""
    )
    reason = _sanitize_md_text(rec.get("reason") or "")
    na = rec.get("next_action") if isinstance(rec.get("next_action"), dict) else {}
    na_kind = _sanitize_md_text(na.get("kind") or "action").replace("`", "'")
    na_text = _sanitize_md_text(na.get("text") or "")

    lines = [
        f"# Reuse-Before-Build Verdict: {verdict}",
        "",
        f"- **Need**: {need}",
        f"- **Generated at**: {generated_at}",
        f"- **Queries**: {queries_text or '(none)'}",
        "",
        "## What I found",
        "",
        "| Repo | Stars | Last push | License | Gate | Total |",
        "|---|---:|---|---|---|---:|",
    ]
    raw_cands = rec.get("candidates")
    cands = raw_cands if isinstance(raw_cands, list) else []
    for cand in cands:
        if not isinstance(cand, dict):
            continue
        total = _numeric_total(cand.get("scores") or {})
        repo_raw = str(cand.get("repo") or "").strip()
        repo_cell = _sanitize_md_cell(repo_raw or "unknown/repo").replace("[", "\\[").replace("]", "\\]")
        raw_url = cand.get("url")
        safe_url = ""
        if isinstance(raw_url, str) and not re.search(r"[\s\x00-\x1f\x7f]", raw_url.strip()):
            parsed_u = urllib.parse.urlparse(raw_url.strip())
            if parsed_u.scheme in {"http", "https"} and parsed_u.netloc:
                safe_url = raw_url.strip().replace("(", "%28").replace(")", "%29")
        repo_md = f"[{repo_cell}]({safe_url})" if safe_url else repo_cell
        lines.append(
            f"| {repo_md} | {_sanitize_md_cell(cand.get('stars', 'unavailable'))} "
            f"| {_sanitize_md_cell(cand.get('pushed_at', 'unavailable'))} "
            f"| {_sanitize_md_cell(cand.get('license', 'unavailable'))} "
            f"| {_sanitize_md_cell(cand.get('gate', 'unavailable'))} | {total}/12 |"
        )
    json_payload = (
        json.dumps(rec, ensure_ascii=False, indent=2)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    lines.extend(
        [
            "",
            "## Verdict & Reason",
            "",
            f"**{verdict}** — {reason}",
            "",
            "## Next Action",
            "",
            f"- `{na_kind}`: {na_text}",
            "",
            VERDICT_JSON_BEGIN,
            json_payload,
            VERDICT_JSON_END,
            "",
        ]
    )
    return "\n".join(lines)


def extract_verdict_from_markdown(markdown: str) -> dict[str, Any] | None:
    if not isinstance(markdown, str):
        return None
    patterns = [
        re.compile(
            re.escape(VERDICT_JSON_BEGIN) + r"\s*(.*?)\s*" + re.escape(VERDICT_JSON_END),
            re.DOTALL,
        ),
        re.compile(r"<!--\s*RBB:VERDICT:JSON\s+([\s\S]*?)\s*-->"),
        re.compile(
            r"<!--\s*RBB:VERDICT:BEGIN\s*-->\s*```(?:json)?\s*([\s\S]*?)\s*```\s*<!--\s*RBB:VERDICT:END\s*-->",
            re.DOTALL,
        ),
    ]
    matches: list[tuple[int, int, str]] = []
    for prio, pat in enumerate(patterns):
        for m in pat.finditer(markdown):
            if m.group(1):
                matches.append((m.start(), -prio, m.group(1)))
    matches.sort(reverse=True)
    for _, _, raw_json in matches:
        try:
            parsed = json.loads(raw_json)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _is_unavailable_fresh_meta(fresh: dict[str, Any] | None) -> bool:
    if not fresh or not isinstance(fresh, dict):
        return True
    if fresh.get("error"):
        return True
    return all(fresh.get(f) in (None, "", "unavailable") for f in ("pushed_at", "license", "stars"))


def _was_archived(old: dict[str, Any]) -> bool:
    if "archived" in old and isinstance(old.get("archived"), bool):
        return old["archived"] is True
    ev = old.get("evidence")
    ev_dict = ev if isinstance(ev, dict) else {}
    return any(
        "archived=true" in str(ev_dict.get(key) or "").lower()
        for key in ("activity", "contribution", "gate")
    )


def check_verdict_staleness(
    record: dict[str, Any],
    fresh_by_repo: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compare a previously exported verdict against newly fetched repository metadata."""
    changes: list[dict[str, Any]] = []
    fresh_map = fresh_by_repo if isinstance(fresh_by_repo, dict) else {}
    raw_cands = record.get("candidates") if isinstance(record, dict) else None
    cands = raw_cands if isinstance(raw_cands, list) else []
    for old in cands:
        if not isinstance(old, dict):
            continue
        raw_repo = old.get("repo")
        repo = raw_repo.strip() if isinstance(raw_repo, str) else ""
        if not repo or not _REPO_SLUG_RE.match(repo):
            changes.append(
                {
                    "repo": repo or "unavailable",
                    "status": "unavailable",
                    "diff": ["invalid owner/repo slug"],
                    "reason": "invalid owner/repo slug",
                }
            )
            continue
        fresh = fresh_map.get(repo)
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
        if isinstance(fresh.get("archived"), bool):
            before_archived = _was_archived(old)
            after_archived = fresh["archived"] is True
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
