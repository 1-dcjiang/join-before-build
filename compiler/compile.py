#!/usr/bin/env python3
"""Compile canonical reuse-before-build sources into per-host artifacts + dist/manifest.json.

Usage:
    python -m compiler.compile                 # compile all registered hosts into dist/
    python -m compiler.compile --check         # verify reproducibility, invariants, budgets, and dist drift
    python -m compiler.compile --host codex    # compile a single host slug
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from compiler.budgets import (
    ALLOWED_TRIM_IDS,
    TRIM_PRIORITY,
    BudgetOverflowError,
    BudgetResult,
    apply_budget,
    join_sections,
    measure_field,
)
from compiler.canonical import (
    ROOT,
    CanonicalSources,
    load_canonical,
    sha256_bytes,
    verify_invariants_intact,
)
from compiler.manifest import (
    build_manifest,
    deterministic_timestamp,
    serialize_manifest,
)
from compiler.renderers import (
    RenderedArtifact,
    agents_md,
    chat_prompt,
    claude_md,
    cursor_mdc,
    skill_dir,
    system_prompt,
)

DIST_MARKER = ".rbb-compiled-dist"
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*\Z")

RENDERERS = {
    "skill_dir": skill_dir.render,
    "agents_md": agents_md.render,
    "claude_md": claude_md.render,
    "cursor_mdc": cursor_mdc.render,
    "chat_prompt": chat_prompt.render,
    "system_prompt": system_prompt.render,
}


@dataclass(frozen=True)
class CompiledHost:
    entry: dict
    files: dict[str, bytes]
    degraded: bool
    error: str | None


@dataclass(frozen=True)
class CompileResult:
    manifest: dict
    files: dict[str, bytes]
    failures: list[str]
    degraded_hosts: list[str]


def _validate_slug(slug: object) -> str:
    if not isinstance(slug, str) or not slug:
        raise ValueError(f"Invalid host slug: {slug!r}")
    if (
        slug in {".", "..", "manifest.json", DIST_MARKER}
        or "/" in slug
        or "\\" in slug
        or "\x00" in slug
        or not _SLUG_RE.match(slug)
    ):
        raise ValueError(f"Invalid host slug: {slug!r}")
    return slug


def _validate_target(slug: str, target: object) -> str:
    if not isinstance(target, str) or not target or "\x00" in target:
        raise ValueError(f"{slug}: invalid host target: {target!r}")
    if (
        ".." in re.split(r"[/\\]", target)
        or ".." in PurePosixPath(target).parts
        or ".." in PureWindowsPath(target).parts
    ):
        raise ValueError(f"{slug}: host target must not contain '..' path segments: {target!r}")
    return target


def _validate_relpath(rel: str) -> Path:
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        raise ValueError(f"Unsafe output relative path: {rel!r}")
    if "\\" in rel:
        raise ValueError(f"Backslash not allowed in output relative path: {rel!r}")
    posix_path = PurePosixPath(rel)
    win_path = PureWindowsPath(rel)
    rel_path = Path(rel)
    if (
        rel.startswith("/")
        or rel_path.is_absolute()
        or posix_path.is_absolute()
        or win_path.is_absolute()
        or bool(win_path.drive)
    ):
        raise ValueError(f"Absolute or drive-qualified output path not allowed: {rel!r}")
    parts = rel.split("/")
    if (
        any(part in {"", ".", ".."} for part in parts)
        or ".." in rel_path.parts
        or ".." in posix_path.parts
    ):
        raise ValueError(f"Invalid path segment in output relative path: {rel!r}")
    if rel == DIST_MARKER or DIST_MARKER in parts:
        raise ValueError(f"Refusing to write reserved marker path: {rel!r}")
    return rel_path


def _safe_output_target(resolved_out: Path, rel: str) -> Path:
    rel_path = _validate_relpath(rel)
    target = (resolved_out / rel_path).resolve()
    if target == resolved_out or not target.is_relative_to(resolved_out):
        raise ValueError(f"Output path escapes output directory: {rel!r}")
    return target


def _default_budget(host: dict) -> dict:
    if "budget" in host and isinstance(host["budget"], dict):
        return host["budget"]
    return {"unit": "chars", "field": "file", "limit": 32000}


def _verify_invariants_intact(text: str, expected_digest: str) -> None:
    verify_invariants_intact(text, expected_digest)


def compile_host(host: dict, sources: CanonicalSources) -> CompiledHost:
    slug = _validate_slug(host["slug"])
    _validate_target(slug, host["target"])
    variant = host["variant"]
    renderer = RENDERERS.get(variant)
    if renderer is None:
        msg = f"{slug}: unsupported variant {variant!r}"
        raise ValueError(msg)

    rendered: RenderedArtifact = renderer(host, sources)
    budget_cfg = _default_budget(host)

    degraded = False
    error: str | None = None
    effective_class = host["class"]
    effective_variant = variant

    try:
        budget_res = apply_budget(slug, rendered.sections, budget_cfg)
    except BudgetOverflowError as exc:
        # Hard rule #3 (§6): fail loudly AND provide a degraded C-class fallback,
        # never silently ship a broken artifact with trimmed invariants.
        degraded = True
        error = str(exc)
        effective_class = "C"
        effective_variant = "chat_prompt"
        fallback_field = (
            "custom_instructions"
            if budget_cfg["field"] == "description"
            else budget_cfg["field"]
        )
        fallback_budget = {
            "unit": budget_cfg["unit"],
            "field": fallback_field,
            "limit": int(budget_cfg["limit"]),
        }
        fallback_host = {
            **host,
            "class": "C",
            "variant": "chat_prompt",
            "lang": "zh",
            "budget": fallback_budget,
        }
        rendered = chat_prompt.render(fallback_host, sources)
        try:
            budget_res = apply_budget(slug, rendered.sections, fallback_budget)
        except BudgetOverflowError:
            for section in rendered.sections:
                if section.trimmable and section.section_id not in ALLOWED_TRIM_IDS:
                    msg = f"Section {section.section_id!r} is not in ALLOWED_TRIM_IDS"
                    raise ValueError(msg)
            trimmed_ids: list[str] = []
            for trim_id in TRIM_PRIORITY:
                trimmed_ids.extend(
                    s.section_id
                    for s in rendered.sections
                    if s.trimmable and s.section_id == trim_id
                )
            protected_sections = [s for s in rendered.sections if not s.trimmable]
            core_text = join_sections(protected_sections)
            core_used = measure_field(core_text, fallback_field, str(budget_cfg["unit"]))
            budget_res = BudgetResult(
                text=core_text,
                unit=str(budget_cfg["unit"]),
                field=str(fallback_field),
                limit=int(budget_cfg["limit"]),
                used=core_used,
                trimmed=trimmed_ids,
            )

    _verify_invariants_intact(budget_res.text, rendered.invariants_digest)

    if effective_variant in {"skill_dir", "cursor_mdc"} and rendered.frontmatter_valid is False:
        fm_err = f"{slug}: invalid {effective_variant} frontmatter"
        error = f"{error}; {fm_err}" if error else fm_err

    _validate_relpath(rendered.primary_relpath)
    primary_rel = f"{slug}/{rendered.primary_relpath}"
    primary_bytes = budget_res.text.encode("utf-8")
    files: dict[str, bytes] = {primary_rel: primary_bytes}
    for rel, content in sorted(rendered.extra_files.items()):
        _validate_relpath(rel)
        extra_rel = f"{slug}/{rel}"
        if extra_rel in files:
            msg = f"{slug}: colliding output path {extra_rel!r}"
            raise ValueError(msg)
        files[extra_rel] = content.encode("utf-8")

    file_records = [
        {
            "path": f"dist/{rel}",
            "bytes": len(raw),
            "sha256": sha256_bytes(raw),
        }
        for rel, raw in sorted(files.items())
    ]

    entry: dict = {
        "slug": slug,
        "name": host["name"],
        "class": host["class"],
        "effective_class": effective_class,
        "variant": effective_variant,
        "target": host["target"],
        "path": f"dist/{primary_rel}",
        "bytes": len(primary_bytes),
        "sha256": sha256_bytes(primary_bytes),
        "budget": {
            "unit": budget_res.unit,
            "field": budget_res.field,
            "limit": int(budget_cfg["limit"]),
            "used": budget_res.used,
        },
        "trimmed": budget_res.trimmed,
        "invariants_digest": rendered.invariants_digest,
        "verified_at": host["verified_at"],
        "source_url": host["source_url"],
        "frontmatter_valid": rendered.frontmatter_valid,
        "degraded": degraded,
        "files": file_records,
    }
    if "paths" in host:
        entry["paths"] = host["paths"]

    return CompiledHost(entry=entry, files=files, degraded=degraded, error=error)


def compile_all(
    root: Path | None = None,
    *,
    hosts_override: list[dict] | None = None,
    only_slugs: set[str] | None = None,
    generated_at: str | None = None,
) -> CompileResult:
    sources = load_canonical(root)
    host_list = hosts_override if hosts_override is not None else sources.registry["hosts"]

    seen_slugs: set[str] = set()
    for host in host_list:
        slug = _validate_slug(host.get("slug"))
        if slug in seen_slugs:
            msg = f"Duplicate host slug: {slug!r}"
            raise ValueError(msg)
        seen_slugs.add(slug)
        _validate_target(slug, host.get("target"))

    if only_slugs:
        unknown = sorted(only_slugs - seen_slugs)
        if unknown:
            msg = f"Unknown host slug(s): {', '.join(unknown)}"
            raise ValueError(msg)
        host_list = [h for h in host_list if h["slug"] in only_slugs]

    entries: list[dict] = []
    all_files: dict[str, bytes] = {}
    failures: list[str] = []
    degraded_hosts: list[str] = []

    for host in host_list:
        compiled = compile_host(host, sources)
        entries.append(compiled.entry)
        for rel, raw in compiled.files.items():
            if rel == "manifest.json" or rel == DIST_MARKER or rel in all_files:
                msg = f"Colliding or reserved output path: {rel!r}"
                raise ValueError(msg)
            all_files[rel] = raw
        if compiled.degraded:
            degraded_hosts.append(host["slug"])
        if compiled.error:
            failures.append(compiled.error)

    timestamp = generated_at or deterministic_timestamp(sources.root)
    manifest = build_manifest(
        canonical_digest=sources.canonical_digest,
        entries=entries,
        generated_at=timestamp,
    )
    all_files["manifest.json"] = serialize_manifest(manifest).encode("utf-8")

    return CompileResult(
        manifest=manifest,
        files=all_files,
        failures=failures,
        degraded_hosts=degraded_hosts,
    )


def validate_safe_out_dir(out_dir: Path, repo_root: Path) -> Path:
    """Refuse unsafe output directories before deleting or writing anything."""
    resolved_out = out_dir.resolve()
    resolved_root = repo_root.resolve()
    if resolved_out.parent == resolved_out:
        raise ValueError(f"Refusing filesystem root as --out-dir: {resolved_out}")
    if resolved_out == Path.home().resolve():
        raise ValueError(f"Refusing home directory as --out-dir: {resolved_out}")
    if resolved_out == resolved_root or resolved_out in resolved_root.parents:
        raise ValueError(
            f"Refusing --out-dir equal to or ancestor of repo root ({resolved_root}): {resolved_out}"
        )
    if ".git" in resolved_out.parts or (resolved_out / ".git").exists():
        raise ValueError(f"Refusing --out-dir inside or containing .git: {resolved_out}")
    if resolved_out.exists():
        if not resolved_out.is_dir():
            raise ValueError(f"Refusing non-directory --out-dir: {resolved_out}")
        if any(resolved_out.iterdir()) and not (resolved_out / DIST_MARKER).is_file():
            raise ValueError(
                f"Refusing to overwrite non-empty directory without {DIST_MARKER}: {resolved_out}"
            )
    return resolved_out


def _merge_scoped_manifest(
    manifest_path: Path,
    new_manifest_raw: bytes,
    scoped_slugs: set[str],
) -> dict | None:
    """Merge freshly compiled entries for scoped slugs into an existing manifest.

    Top-level canonical_digest is left at its prior value because hosts outside
    scoped_slugs were not rebuilt on disk by this invocation.
    """
    try:
        new_manifest = json.loads(new_manifest_raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    new_entries = new_manifest.get("entries") if isinstance(new_manifest, dict) else None
    if not isinstance(new_entries, list):
        return None

    existing: dict = {}
    if manifest_path.is_file():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, ValueError):
            existing = {}
    old_entries = existing.get("entries")
    if not isinstance(old_entries, list):
        return None

    merged_entries = [
        e for e in old_entries if isinstance(e, dict) and e.get("slug") not in scoped_slugs
    ]
    merged_entries.extend(
        e for e in new_entries if isinstance(e, dict) and e.get("slug") in scoped_slugs
    )
    merged_entries.sort(key=lambda e: str(e.get("slug", "")))
    merged = dict(existing)
    merged["entries"] = merged_entries
    return merged


def write_output(
    out_dir: Path,
    files: dict[str, bytes],
    *,
    repo_root: Path = ROOT,
    only_slugs: set[str] | None = None,
) -> None:
    resolved_out = validate_safe_out_dir(out_dir, repo_root)
    scoped_slugs: set[str] | None = None
    if only_slugs:
        scoped_slugs = {_validate_slug(slug) for slug in only_slugs}

    # Validate all output relative paths before modifying anything on disk.
    for rel in sorted(files):
        _safe_output_target(resolved_out, rel)

    has_other_hosts = bool(
        scoped_slugs
        and resolved_out.exists()
        and any(
            p.name not in ({DIST_MARKER, "manifest.json"} | scoped_slugs)
            for p in resolved_out.iterdir()
        )
    )

    if has_other_hosts and scoped_slugs is not None:
        prefixes = tuple(f"{slug}/" for slug in sorted(scoped_slugs))
        for slug in sorted(scoped_slugs):
            raw_slug_dir = resolved_out / slug
            if raw_slug_dir.is_symlink():
                raw_slug_dir.unlink()
            else:
                slug_dir = _safe_output_target(resolved_out, slug)
                if slug_dir.exists():
                    if slug_dir.is_dir():
                        shutil.rmtree(slug_dir)
                    else:
                        slug_dir.unlink()
        (resolved_out / DIST_MARKER).write_bytes(b"reuse-before-build compiled dist\n")
        for rel, raw in sorted(files.items()):
            if not rel.startswith(prefixes):
                continue
            target = _safe_output_target(resolved_out, rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        new_manifest_raw = files.get("manifest.json")
        if new_manifest_raw is not None:
            manifest_target = _safe_output_target(resolved_out, "manifest.json")
            merged_manifest = _merge_scoped_manifest(
                manifest_target, new_manifest_raw, scoped_slugs
            )
            if merged_manifest is not None:
                manifest_target.write_text(
                    serialize_manifest(merged_manifest), encoding="utf-8", newline="\n"
                )
        return

    if resolved_out.exists():
        shutil.rmtree(resolved_out)
    resolved_out.mkdir(parents=True, exist_ok=True)
    (resolved_out / DIST_MARKER).write_bytes(b"reuse-before-build compiled dist\n")
    for rel, raw in sorted(files.items()):
        target = _safe_output_target(resolved_out, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)


def verify_disk_matches(
    out_dir: Path,
    expected_files: dict[str, bytes],
    *,
    only_slugs: set[str] | None = None,
) -> list[str]:
    """Compare an existing dist/ directory byte-for-byte against freshly compiled output."""
    diffs: list[str] = []
    if only_slugs:
        scoped_slugs = sorted(_validate_slug(slug) for slug in only_slugs)
        prefixes = tuple(f"{slug}/" for slug in scoped_slugs)
        actual_relpaths: set[str] = set()
        for slug in scoped_slugs:
            slug_dir = out_dir / slug
            if slug_dir.is_dir():
                for p in slug_dir.rglob("*"):
                    if p.is_file():
                        rel = p.relative_to(out_dir).as_posix()
                        if rel != DIST_MARKER:
                            actual_relpaths.add(rel)
            elif slug_dir.is_file():
                actual_relpaths.add(slug)
        expected_relpaths = {
            rel for rel in expected_files if rel.startswith(prefixes)
        }
    else:
        actual_relpaths = {
            p.relative_to(out_dir).as_posix()
            for p in out_dir.rglob("*")
            if p.is_file() and p.relative_to(out_dir).as_posix() != DIST_MARKER
        }
        expected_relpaths = set(expected_files.keys())

    for missing in sorted(expected_relpaths - actual_relpaths):
        diffs.append(f"missing in {out_dir.name}/: {missing}")
    for extra in sorted(actual_relpaths - expected_relpaths):
        diffs.append(f"unexpected file in {out_dir.name}/: {extra}")
    for rel in sorted(expected_relpaths & actual_relpaths):
        actual = (out_dir / Path(rel)).read_bytes()
        if actual != expected_files[rel]:
            diffs.append(f"content drift in {out_dir.name}/: {rel}")
    return diffs


def _utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    parser = argparse.ArgumentParser(
        description="Compile canonical reuse-before-build sources into dist/<host>/ + manifest.json"
    )
    parser.add_argument(
        "--out-dir",
        default="dist",
        help="Output directory (relative to repo root or absolute), default: dist",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify budgets, invariants, reproducibility, and existing dist/ consistency without modifying dist/",
    )
    parser.add_argument(
        "--host",
        action="append",
        default=[],
        help="Compile only the specified host slug (repeatable)",
    )
    args = parser.parse_args(argv)

    out_path = Path(args.out_dir)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    only_slugs = set(args.host) if args.host else None

    try:
        if not args.check:
            validate_safe_out_dir(out_path, ROOT)
        result = compile_all(ROOT, only_slugs=only_slugs)
    except (OSError, ValueError) as exc:
        print(f"FAIL  {exc}", file=sys.stderr)
        return 2

    if result.failures:
        for err in result.failures:
            print(f"FAIL  {err}", file=sys.stderr)
        return 1

    if args.check:
        # Verify deterministic reproducibility across two back-to-back builds.
        second = compile_all(ROOT, only_slugs=only_slugs)
        if result.files != second.files:
            print("FAIL  non-deterministic compiler output between consecutive runs", file=sys.stderr)
            return 1
        if out_path.exists():
            diffs = verify_disk_matches(out_path, result.files, only_slugs=only_slugs)
            if diffs:
                for diff in diffs[:20]:
                    print(f"FAIL  {diff}", file=sys.stderr)
                if len(diffs) > 20:
                    print(f"... and {len(diffs) - 20} more differences", file=sys.stderr)
                return 1
        print(
            f"PASS  compiled {len(result.manifest['entries'])} hosts "
            f"({len(result.files)} files, canonical={result.manifest['canonical_digest'][:23]}…)"
        )
        return 0

    write_output(out_path, result.files, only_slugs=only_slugs)
    print(
        f"OK  wrote {len(result.manifest['entries'])} hosts "
        f"({len(result.files)} files) to {out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
