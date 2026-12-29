"""Class C renderer: chat custom instructions (Chinese and English)."""

from __future__ import annotations

from compiler.budgets import BudgetOverflowError, RenderSection, apply_budget
from compiler.canonical import CanonicalSources, verify_invariants_intact
from compiler.renderers import RenderedArtifact
from compiler.renderers._common import (
    EN_CHAT_PROTECTED_TAIL,
    EN_WORKED_EXAMPLES,
    ZH_CHAT_PROTECTED_TAIL,
    declaration_line,
)


def _zh_sections(host: dict, sources: CanonicalSources) -> list[RenderSection]:
    return [
        RenderSection(
            "header",
            f"# 先复用，再新建（{host['name']} · v{sources.version}）",
            trimmable=False,
        ),
        RenderSection("invariants", sources.zh_invariants_block, trimmable=False),
        RenderSection("chat-tail", ZH_CHAT_PROTECTED_TAIL, trimmable=False),
        RenderSection(
            "declaration",
            declaration_line(
                host["slug"],
                changed="chat_prompt(zh)",
                unsupported="file-bundle,local-scripts",
            ),
            trimmable=False,
        ),
    ]


def _en_sections(host: dict, sources: CanonicalSources) -> list[RenderSection]:
    return [
        RenderSection(
            "header",
            f"# Reuse Before Build ({host['name']} · v{sources.version})",
            trimmable=False,
        ),
        RenderSection("invariants", sources.en_invariants_block, trimmable=False),
        RenderSection("chat-tail", EN_CHAT_PROTECTED_TAIL, trimmable=False),
        RenderSection("worked-examples", EN_WORKED_EXAMPLES, trimmable=True),
        RenderSection(
            "declaration",
            declaration_line(
                host["slug"],
                changed="chat_prompt(en)",
                unsupported="file-bundle,local-scripts",
            ),
            trimmable=False,
        ),
    ]


def _render_companion(
    host: dict,
    sections: list[RenderSection],
    expected_digest: str,
) -> str | None:
    raw_budget = host.get("budget")
    if isinstance(raw_budget, dict):
        budget = dict(raw_budget)
        if budget.get("field") == "description":
            budget["field"] = "custom_instructions"
    else:
        budget = {"unit": "chars", "field": "custom_instructions", "limit": 32000}
    try:
        budget_res = apply_budget(host["slug"], sections, budget)
        verify_invariants_intact(budget_res.text, expected_digest)
    except (BudgetOverflowError, ValueError):
        return None
    return budget_res.text


def render(host: dict, sources: CanonicalSources) -> RenderedArtifact:
    lang = host.get("lang", "zh")
    zh_secs = _zh_sections(host, sources)
    en_secs = _en_sections(host, sources)

    if lang == "zh":
        companion = _render_companion(
            host,
            en_secs,
            f"sha256:{sources.en_invariants_sha256}",
        )
        extra_files = {"chat_prompt.en.md": companion} if companion is not None else {}
        return RenderedArtifact(
            primary_relpath="chat_prompt.zh.md",
            sections=zh_secs,
            invariants_digest=f"sha256:{sources.zh_invariants_sha256}",
            frontmatter_valid=None,
            extra_files=extra_files,
        )

    companion = _render_companion(
        host,
        zh_secs,
        f"sha256:{sources.zh_invariants_sha256}",
    )
    extra_files = {"chat_prompt.zh.md": companion} if companion is not None else {}
    return RenderedArtifact(
        primary_relpath="chat_prompt.en.md",
        sections=en_secs,
        invariants_digest=f"sha256:{sources.en_invariants_sha256}",
        frontmatter_valid=None,
        extra_files=extra_files,
    )
