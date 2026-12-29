"""Class B renderer: AGENTS.md and repository rule markdown files."""

from __future__ import annotations

import re

from compiler.canonical import CanonicalSources
from compiler.renderers import RenderedArtifact
from compiler.renderers._common import standard_en_sections

_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _target_relpath(target: str) -> str:
    raw = target.strip()
    if (
        "\0" in raw
        or "\\" in raw
        or ":" in raw
        or raw.startswith("/")
        or ".." in raw.split("/")
    ):
        raise ValueError(f"Unsafe agents_md target path: {target!r}")
    if not raw or raw.endswith("/") or "*" in raw or "→" in raw or any(c.isspace() for c in raw):
        return "AGENTS.md"
    parts = raw.split("/")
    if any(not part or part == "." or not _SEGMENT_RE.fullmatch(part) for part in parts):
        raise ValueError(f"Invalid agents_md target path: {target!r}")
    return "/".join(parts)


def render(host: dict, sources: CanonicalSources) -> RenderedArtifact:
    relpath = _target_relpath(host["target"])
    header = (
        f"# Reuse Before Build ({host['name']})\n\n"
        f"> Target: `{host['target']}` · Canonical v{sources.version}\n\n"
        "## Core rules"
    )
    sections = standard_en_sections(
        header=header,
        host=host,
        sources=sources,
        changed=f"repo-rule-file({relpath})",
        unsupported="none",
    )
    return RenderedArtifact(
        primary_relpath=relpath,
        sections=sections,
        invariants_digest=f"sha256:{sources.en_invariants_sha256}",
        frontmatter_valid=None,
        extra_files={},
    )
