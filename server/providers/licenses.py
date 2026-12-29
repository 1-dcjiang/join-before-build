"""SPDX license compatibility scoring and obligations (aligned with repo-triage.md)."""

from __future__ import annotations

import re
from dataclasses import dataclass

PERMISSIVE_SPDX = frozenset({
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "0BSD",
    "Unlicense",
    "CC0-1.0",
    "Zlib",
})
WEAK_COPYLEFT_SPDX = frozenset({
    "MPL-2.0",
    "LGPL-2.1",
    "LGPL-2.1-only",
    "LGPL-2.1-or-later",
    "LGPL-3.0",
    "LGPL-3.0-only",
    "LGPL-3.0-or-later",
    "EPL-2.0",
})
STRONG_COPYLEFT_SPDX = frozenset({
    "GPL-2.0",
    "GPL-2.0-only",
    "GPL-2.0-or-later",
    "GPL-3.0",
    "GPL-3.0-only",
    "GPL-3.0-or-later",
})
NETWORK_COPYLEFT_SPDX = frozenset({
    "AGPL-3.0",
    "AGPL-3.0-only",
    "AGPL-3.0-or-later",
})
FAIL_CLOSED_SPDX = frozenset({
    "UNLICENSED",
    "PROPRIETARY",
    "UNKNOWN",
    "UNVERIFIED",
    "OTHER",
    "SSPL-1.0",
    "BSL-1.1",
    "BUSL-1.1",
})

_CANONICAL_SPDX: dict[str, tuple[str, str]] = {
    **{lic.lower(): (lic, "permissive") for lic in PERMISSIVE_SPDX},
    **{lic.lower(): (lic, "weak-copyleft") for lic in WEAK_COPYLEFT_SPDX},
    **{lic.lower(): (lic, "strong-copyleft") for lic in STRONG_COPYLEFT_SPDX},
    **{lic.lower(): (lic, "network-copyleft") for lic in NETWORK_COPYLEFT_SPDX},
    **{lic.lower(): (lic, "restricted") for lic in FAIL_CLOSED_SPDX},
}

_CATEGORY_PRIORITY: dict[str, int] = {
    "permissive": 5,
    "weak-copyleft": 4,
    "strong-copyleft": 3,
    "unknown": 2,
    "network-copyleft": 1,
    "restricted": 0,
    "none": 0,
}

OBLIGATIONS_BY_GROUP = {
    "permissive": "Keep copyright & LICENSE notice (Apache-2.0 also requires NOTICE + patent terms).",
    "weak-copyleft": "File/library-level copyleft: disclose modifications to the covered files/library.",
    "strong-copyleft": "Copyleft on distribution: derivative works distributed must disclose source under same license.",
    "network-copyleft": "Network copyleft (AGPL): offering over a network triggers full source disclosure.",
    "none": "无 LICENSE = 默认保留所有权利，禁止复制/提交",
    "noassertion": "GitHub 未自动识别 LICENSE 文件，需人工核对",
    "restricted": "Non-commercial, proprietary, or source-available restricted license — do not reuse without legal clearance.",
    "unknown": "Unrecognized or custom license — read LICENSE file manually before reusing.",
}

_SPDX_TOKEN_RE = re.compile(r"\(|\)|[^\s()]+")


@dataclass(frozen=True)
class LicenseAssessment:
    spdx: str
    category: str
    score: int  # 0..2 scale per repo-triage.md
    obligation: str


def normalize_spdx(raw: str | None) -> str:
    if not raw or not raw.strip():
        return "NOASSERTION"
    cleaned = " ".join(raw.strip().split())
    if cleaned.upper() in {"NONE", "NOASSERTION", "UNAVAILABLE"}:
        return cleaned.upper()
    return cleaned


def _canonicalize_atom(atom: str) -> str:
    cleaned = atom.strip()
    if cleaned.endswith("+") and len(cleaned) > 1:
        cleaned = f"{cleaned[:-1]}-or-later"
    entry = _CANONICAL_SPDX.get(cleaned.lower())
    return entry[0] if entry else cleaned


def _assess_single(atom: str) -> LicenseAssessment:
    spdx = _canonicalize_atom(atom)
    upper = spdx.upper()
    if upper == "NOASSERTION":
        return LicenseAssessment(spdx="NOASSERTION", category="none", score=0, obligation=OBLIGATIONS_BY_GROUP["noassertion"])
    if upper == "NONE":
        return LicenseAssessment(spdx="NONE", category="none", score=0, obligation=OBLIGATIONS_BY_GROUP["none"])
    if upper == "UNAVAILABLE":
        return LicenseAssessment(
            spdx="unavailable",
            category="unknown",
            score=0,
            obligation="License could not be fetched; verify LICENSE manually.",
        )
    if upper.startswith("CC-BY-NC") or upper in FAIL_CLOSED_SPDX:
        return LicenseAssessment(
            spdx=spdx,
            category="restricted",
            score=0,
            obligation=OBLIGATIONS_BY_GROUP["restricted"],
        )

    entry = _CANONICAL_SPDX.get(spdx.lower())
    if entry:
        canonical, category = entry
        if category == "permissive":
            return LicenseAssessment(spdx=canonical, category="permissive", score=2, obligation=OBLIGATIONS_BY_GROUP["permissive"])
        if category == "weak-copyleft":
            return LicenseAssessment(spdx=canonical, category="weak-copyleft", score=2, obligation=OBLIGATIONS_BY_GROUP["weak-copyleft"])
        if category == "strong-copyleft":
            return LicenseAssessment(spdx=canonical, category="strong-copyleft", score=1, obligation=OBLIGATIONS_BY_GROUP["strong-copyleft"])
        if category == "network-copyleft":
            return LicenseAssessment(spdx=canonical, category="network-copyleft", score=0, obligation=OBLIGATIONS_BY_GROUP["network-copyleft"])

    return LicenseAssessment(spdx=spdx, category="unknown", score=1, obligation=OBLIGATIONS_BY_GROUP["unknown"])


class _SpdxExprParser:
    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self) -> str:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self) -> LicenseAssessment:
        res = self._parse_or()
        if self.pos != len(self.tokens):
            raise ValueError("unexpected trailing token")
        return res

    def _parse_or(self) -> LicenseAssessment:
        items = [self._parse_and()]
        while (tok := self.peek()) is not None and tok.upper() == "OR":
            self.consume()
            items.append(self._parse_and())
        if len(items) == 1:
            return items[0]
        best = max(items, key=lambda a: (a.score, _CATEGORY_PRIORITY.get(a.category, 0)))
        return LicenseAssessment(
            spdx=" OR ".join(a.spdx for a in items),
            category=best.category,
            score=best.score,
            obligation=best.obligation,
        )

    def _parse_and(self) -> LicenseAssessment:
        items = [self._parse_with()]
        while (tok := self.peek()) is not None and tok.upper() == "AND":
            self.consume()
            items.append(self._parse_with())
        if len(items) == 1:
            return items[0]
        strictest = min(items, key=lambda a: (a.score, _CATEGORY_PRIORITY.get(a.category, 0)))
        return LicenseAssessment(
            spdx=" AND ".join(a.spdx for a in items),
            category=strictest.category,
            score=strictest.score,
            obligation=strictest.obligation,
        )

    def _parse_with(self) -> LicenseAssessment:
        base = self._parse_atom()
        tok = self.peek()
        if tok is not None and tok.upper() == "WITH":
            self.consume()
            exc = self.peek()
            if exc is None or exc in {"(", ")"} or exc.upper() in {"AND", "OR", "WITH"}:
                raise ValueError("missing exception after WITH")
            self.consume()
            return LicenseAssessment(
                spdx=f"{base.spdx} WITH {exc}",
                category=base.category,
                score=base.score,
                obligation=f"{base.obligation} (exception: {exc})",
            )
        return base

    def _parse_atom(self) -> LicenseAssessment:
        tok = self.peek()
        if tok is None:
            raise ValueError("unexpected end of expression")
        if tok == "(":
            self.consume()
            inner = self._parse_or()
            if self.peek() != ")":
                raise ValueError("unclosed parenthesis")
            self.consume()
            return LicenseAssessment(
                spdx=f"({inner.spdx})",
                category=inner.category,
                score=inner.score,
                obligation=inner.obligation,
            )
        if tok == ")" or tok.upper() in {"AND", "OR", "WITH"}:
            raise ValueError(f"unexpected operator {tok!r}")
        self.consume()
        return _assess_single(tok)


def assess_license(raw: str | None) -> LicenseAssessment:
    spdx = normalize_spdx(raw)
    if spdx in {"NONE", "NOASSERTION", "UNAVAILABLE"}:
        return _assess_single(spdx)

    tokens = _SPDX_TOKEN_RE.findall(spdx)
    if len(tokens) > 1:
        has_expr_ops = any(t in {"(", ")"} or t.upper() in {"AND", "OR", "WITH"} for t in tokens)
        if has_expr_ops:
            try:
                return _SpdxExprParser(tokens).parse()
            except ValueError:
                return _assess_single(spdx)
        # Multi-word non-SPDX description (e.g. "See LICENSE")
        return _assess_single(spdx)

    return _assess_single(spdx)
