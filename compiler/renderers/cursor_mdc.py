"""Class B renderer: Cursor .cursor/rules/reuse-before-build.mdc."""

from __future__ import annotations

import json
import re

from compiler.canonical import CanonicalSources, parse_frontmatter
from compiler.renderers import RenderedArtifact
from compiler.renderers._common import standard_en_sections

DEFAULT_RELPATH = ".cursor/rules/reuse-before-build.mdc"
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
        raise ValueError(f"Unsafe cursor_mdc target path: {target!r}")
    if (
        not raw
        or raw.endswith("/")
        or "*" in raw
        or "→" in raw
        or any(c.isspace() for c in raw)
        or not raw.endswith(".mdc")
    ):
        return DEFAULT_RELPATH
    parts = raw.split("/")
    if any(not part or part == "." or not _SEGMENT_RE.fullmatch(part) for part in parts):
        raise ValueError(f"Invalid cursor_mdc target path: {target!r}")
    return "/".join(parts)


def validate_mdc_frontmatter(text: str) -> bool:
    fm = parse_frontmatter(text)
    if fm is None:
        return False
    desc = fm.get("description", "")
    globs = fm.get("globs", "").strip()
    always_apply = str(fm.get("alwaysApply", "")).strip().lower()
    return bool(
        desc.strip()
        and len(desc) <= 500
        and globs
        and always_apply in {"true", "false"}
    )


def render(host: dict, sources: CanonicalSources) -> RenderedArtifact:
    relpath = _target_relpath(host.get("target", DEFAULT_RELPATH))
    desc_json = json.dumps(" ".join(sources.description.splitlines()), ensure_ascii=False)
    frontmatter = (
        "---\n"
        "name: reuse-before-build\n"
        f"description: {desc_json}\n"
        'globs: ["**/*"]\n'
        "alwaysApply: true\n"
        "---\n\n"
        "# Reuse Before Build (Cursor Rule)\n\n"
        "## Core rules"
    )
    sections = standard_en_sections(
        header=frontmatter,
        host=host,
        sources=sources,
        changed=f"cursor-mdc-frontmatter({relpath})",
        unsupported="none",
    )
    return RenderedArtifact(
        primary_relpath=relpath,
        sections=sections,
        invariants_digest=f"sha256:{sources.en_invariants_sha256}",
        frontmatter_valid=validate_mdc_frontmatter(frontmatter),
        extra_files={},
    )
