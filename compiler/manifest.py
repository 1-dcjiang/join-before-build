"""Generate and validate dist/manifest.json."""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
from pathlib import Path

DEFAULT_TIMESTAMP = "2026-12-25T00:00:00Z"


def _epoch_to_iso(raw: str) -> str | None:
    if not (raw.isascii() and raw.isdigit()):
        return None
    try:
        ts = dt.datetime.fromtimestamp(int(raw), tz=dt.timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def _git_read_env() -> dict[str, str]:
    # Drop incomplete/empty-value GIT_CONFIG_COUNT groups (e.g. wrapper shells
    # exporting GIT_CONFIG_VALUE_0=""), which make git exit 128 on any command.
    env = dict(os.environ)
    raw_count = env.get('GIT_CONFIG_COUNT', '')
    keys = [k for k in env if k.startswith('GIT_CONFIG_KEY_') or k.startswith('GIT_CONFIG_VALUE_')]
    if raw_count and all(env.get(f'GIT_CONFIG_VALUE_{i}', None) for i in range(int(raw_count) if raw_count.isdigit() else -1)):
        return env
    for k in ('GIT_CONFIG_COUNT', *keys):
        env.pop(k, None)
    return env


def deterministic_timestamp(root: Path) -> str:
    """Return a deterministic ISO-8601 UTC timestamp for reproducible builds."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    parsed_epoch = _epoch_to_iso(epoch)
    if parsed_epoch is not None:
        return parsed_epoch

    if (root / ".git").exists():
        for _attempt in range(3):
            try:
                proc = subprocess.run(
                    ["git", "-C", str(root), "log", "-1", "--format=%ct"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                    timeout=10,
                    env=_git_read_env(),
                )
                if proc.returncode == 0:
                    git_ts = _epoch_to_iso(proc.stdout.strip())
                    if git_ts is not None:
                        return git_ts
            except (OSError, subprocess.SubprocessError):
                continue
    return DEFAULT_TIMESTAMP


def build_manifest(
    *,
    canonical_digest: str,
    entries: list[dict],
    generated_at: str,
) -> dict:
    return {
        "version": 1,
        "generated_at": generated_at,
        "canonical_digest": canonical_digest,
        "entries": entries,
    }


def serialize_manifest(manifest: dict) -> str:
    return json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
