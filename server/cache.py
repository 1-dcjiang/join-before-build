"""Lightweight TTL disk cache under server/cache/ (never stores credentials)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / "cache"
DEFAULT_MAX_ENTRIES = 500
_NAMESPACE_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]")


def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


class DiskCache:
    def __init__(
        self,
        directory: Path | None = None,
        ttl_seconds: int | None = 1800,
        max_entries: int | None = DEFAULT_MAX_ENTRIES,
    ) -> None:
        self.directory = Path(directory or DEFAULT_CACHE_DIR)
        self.ttl_seconds = None if ttl_seconds is None else max(0, int(ttl_seconds))
        self.max_entries = None if max_entries is None else max(0, int(max_entries))

    def _key_path(self, namespace: str, key: str) -> Path:
        safe_ns = _NAMESPACE_UNSAFE_RE.sub("_", str(namespace))[:40] or "ns"
        digest = hashlib.sha256(
            json.dumps([namespace, key], ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:32]
        base_dir = self.directory.resolve()
        path = (base_dir / f"{safe_ns}_{digest}.json").resolve()
        if not path.is_relative_to(base_dir):
            msg = f"Cache path escapes cache directory: {path}"
            raise ValueError(msg)
        return path

    def get(self, namespace: str, key: str) -> Any | None:
        path = self._key_path(namespace, key)
        if self.ttl_seconds == 0:
            if path.is_file():
                _unlink_quietly(path)
            return None
        if not path.is_file():
            return None
        try:
            raw_text = path.read_text(encoding="utf-8")
        except OSError:
            return None
        try:
            payload = json.loads(raw_text)
        except ValueError:
            _unlink_quietly(path)
            return None
        if not isinstance(payload, dict):
            _unlink_quietly(path)
            return None
        raw_stored_at = payload.get("stored_at")
        if isinstance(raw_stored_at, bool) or not isinstance(raw_stored_at, (int, float)):
            _unlink_quietly(path)
            return None
        stored_at = float(raw_stored_at)
        if not math.isfinite(stored_at):
            _unlink_quietly(path)
            return None
        if self.ttl_seconds is not None and self.ttl_seconds >= 0:
            if self.ttl_seconds == 0 or (time.time() - stored_at) > self.ttl_seconds:
                _unlink_quietly(path)
                return None
        return payload.get("data")

    def _evict_if_needed(self, *, keep: Path | None = None) -> None:
        if self.max_entries is None:
            return
        try:
            entries: list[tuple[int, str, Path]] = []
            for entry in self.directory.iterdir():
                if entry.suffix != ".json" or not entry.is_file():
                    continue
                try:
                    mtime_ns = entry.stat().st_mtime_ns
                except OSError:
                    continue
                entries.append((mtime_ns, entry.name, entry))
            overflow = len(entries) - self.max_entries
            if overflow <= 0:
                return
            entries.sort(key=lambda item: (item[0], item[1]))
            removed = 0
            for _, _, old_path in entries:
                if removed >= overflow:
                    break
                if keep is not None and old_path.resolve() == keep:
                    continue
                _unlink_quietly(old_path)
                removed += 1
        except OSError:
            return

    def set(self, namespace: str, key: str, data: Any) -> None:
        if self.ttl_seconds == 0 or self.max_entries == 0:
            return
        body = json.dumps(
            {"stored_at": time.time(), "data": data},
            ensure_ascii=False,
            allow_nan=False,
        )
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self._key_path(namespace, key)
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{path.name}.",
                suffix=".tmp",
                dir=str(self.directory),
            )
        except OSError:
            return
        tmp_path = Path(tmp_name)
        fh_opened = False
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh_opened = True
                fh.write(body)
            replaced = False
            for attempt in range(5):
                try:
                    os.replace(tmp_path, path)
                    replaced = True
                    break
                except PermissionError:
                    if attempt < 4:
                        time.sleep(0.02 * (attempt + 1))
            if not replaced:
                _unlink_quietly(tmp_path)
                return
        except OSError:
            if not fh_opened:
                try:
                    os.close(fd)
                except OSError:
                    pass
            _unlink_quietly(tmp_path)
            return
        except BaseException:
            if not fh_opened:
                try:
                    os.close(fd)
                except OSError:
                    pass
            _unlink_quietly(tmp_path)
            raise
        self._evict_if_needed(keep=path)
