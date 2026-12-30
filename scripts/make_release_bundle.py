#!/usr/bin/env python3
"""为下游 vendor 与静态站打一份可校验的发布包。

产物（放在 --out-dir）：
  reuse-before-build-v<version>.zip       **精简技能安装包**（编译器 skill_dir 运行产物 + 说明），可直接拖进 skills 目录
                                           （完整源码请用 GitHub Release 自带的 Source code 压缩包，不再把 evals/tests 塞进技能包）
  reuse-before-build-dist-v<version>.zip  编译器产出的全量 dist/（54 宿主 + manifest.json）
  manifest.json                           编译器产出的宿主产物索引（供静态站从 Release 读取）
  integration-seam.md                     接入口与薄适配层指南，供 vendor 直接读
  SHA256SUMS                              上面四个文件的 sha256，`sha256sum -c` 可直接验

安全约束：
  - `--version` 必须与 SKILL.md 的 `version` 一致；
  - `v<version>` tag 必须存在，且必须指向当前 HEAD；
  - 工作区必须干净（`git status --porcelain --untracked-files=no` 为空；未跟踪的本地缓存不影响打包内容）；
  - 目标产物已存在时拒绝覆盖，和 repo_scan 的输出策略一致。

用法：
    python scripts/make_release_bundle.py --version 1.3.9 --out-dir release-out
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

__version__ = "1.3.18"

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compiler.compile import compile_all  # noqa: E402

ZIP_FIXED_TIME = (2026, 12, 25, 0, 0, 0)
_FRONTMATTER_RX = re.compile(r"\A(?:\ufeff)?---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)
_VERSION_RX = re.compile(
    r"""^version:[ \t]*(?:(["'])([0-9][0-9A-Za-z._-]*)\1|([0-9][0-9A-Za-z._-]*))[ \t]*$""",
    re.MULTILINE,
)


def _utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_version() -> str:
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    fm = _FRONTMATTER_RX.match(text)
    if not fm:
        raise ValueError("SKILL.md 缺少 YAML frontmatter")
    match = _VERSION_RX.search(fm.group(1))
    if not match:
        raise ValueError("SKILL.md frontmatter 缺少 version")
    return match.group(2) or match.group(3)


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _git_required(*args: str) -> str:
    proc = _git(*args)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise ValueError(f"git {' '.join(args)} 失败：{detail or '返回非零'}")
    return proc.stdout.strip()


def ensure_release_policy(version: str) -> str:
    """确认 version 与 SKILL.md、tag、HEAD、工作区四者一致，返回 tag 名。"""
    skill_version = read_version()
    if version != skill_version:
        raise ValueError(
            f"--version {version!r} 与 SKILL.md 的 {skill_version!r} 不一致；"
            "先改版本再打包，避免包名与规则版本分叉"
        )
    status_proc = _git("status", "--porcelain", "--untracked-files=no")
    if status_proc.returncode != 0:
        detail = (status_proc.stderr or status_proc.stdout or "").strip()
        raise ValueError(f"git status 失败：{detail or '返回非零'}")
    if status_proc.stdout.strip():
        raise ValueError("工作区不干净：commit 或 stash 后再打发布包")
    tag = f"v{version}"
    tag_commit = _git_required("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}")
    head_commit = _git_required("rev-parse", "HEAD")
    if tag_commit != head_commit:
        raise ValueError(f"tag {tag} 不指向当前 HEAD（{tag_commit} != {head_commit}）")
    return tag


def _normalize_zip_rel(rel: str) -> str:
    if not rel or "\x00" in rel or "\\" in rel or ":" in rel or rel.startswith("/") or rel.endswith("/"):
        raise ValueError(f"非法的 dist 相对路径：{rel!r}")
    parts = [part for part in rel.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"非法的 dist 相对路径：{rel!r}")
    return "/".join(parts)


def _compile_dist_files() -> dict[str, bytes]:
    compiled = compile_all(ROOT)
    if compiled.failures:
        raise ValueError("编译器校验失败，拒绝打发布包：" + "; ".join(compiled.failures))
    if "manifest.json" not in compiled.files:
        raise ValueError("编译产物缺少 manifest.json，拒绝打发布包")
    normalized: dict[str, bytes] = {}
    for rel, raw in sorted(compiled.files.items()):
        norm = _normalize_zip_rel(rel)
        if norm in normalized:
            raise ValueError(f"编译产物路径重复：{norm!r}")
        normalized[norm] = raw
    return normalized


_SKILL_ZIP_README = """# reuse-before-build (runtime skill package)

Version {version} · MIT · Minimal skill bundle for Agent Skills hosts (no evals, tests or dev servers inside).

## Install

Drop this whole folder (`reuse-before-build-{version}/`) into your host's skills directory and rename it to `reuse-before-build` (or keep it next to other skill folders per your host's convention):

- Claude / generic skills: `~/.claude/skills/reuse-before-build/` (or `~/.agents/skills/reuse-before-build/`)
- DeepSeek Harness (`dsh`): `~/.dsh/skills/reuse-before-build/`

## What is inside

- `SKILL.md` — canonical skill rules (injected when the skill triggers).
- `QUICK_PROMPT.md` — ~109-word / 137-token standalone prompt: paste into chat custom instructions if your host does not load skills or is a small model.
- `references/` — progressive-disclosure references loaded on demand (Chinese guide, scoring, triage, contribution, seam, examples, host adapters).
- `scripts/` — optional local helpers: `repo_scan.py`, `prompt_digest.py`, `verify_localized.py`.
- `localization.contract.json`, `prompt-digests.json` — machine-readable invariants and prompt hashes.

Full documentation, all 54 host rule files and experiment history: https://github.com/1-dcjiang/reuse-before-build
"""


def _skill_package_files(version: str) -> dict[str, bytes]:
    """Return runtime skill files (relative to package root) built by the skill_dir compiler."""
    from compiler.canonical import load_canonical
    from compiler.compile import compile_host

    sources = load_canonical(ROOT)
    host = next(
        (h for h in sources.registry["hosts"] if h.get("variant") == "skill_dir" and h.get("slug") == "agent-skills"),
        None,
    )
    if host is None:
        raise ValueError("hosts.registry.json 缺少 agent-skills skill_dir 宿主")
    compiled = compile_host(host, sources)
    if compiled.error or not compiled.files:
        raise ValueError(f"skill_dir 编译失败：{compiled.error}")

    files: dict[str, bytes] = {}
    marker = "skill/"
    for rel, raw in sorted(compiled.files.items()):
        norm = _normalize_zip_rel(rel)
        if marker not in norm:
            raise ValueError(f"skill_dir 产物路径异常：{rel!r}")
        inner = norm.split(marker, 1)[1]
        files[_normalize_zip_rel(inner)] = raw
    if "SKILL.md" not in files:
        raise ValueError("skill_dir 产物缺少 SKILL.md")
    files["README.md"] = _SKILL_ZIP_README.format(version=version).encode("utf-8")
    return files


def _write_skill_archive(version: str, dest: Path) -> Path:
    files = _skill_package_files(version)
    prefix = f"reuse-before-build-{version}/"
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for inner_rel, raw in sorted(files.items()):
            info = zipfile.ZipInfo(filename=prefix + inner_rel, date_time=ZIP_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    if not dest.is_file():
        raise ValueError(f"未能写出技能安装包 {dest}")
    return dest


def _write_dist_assets(version: str, out_dir: Path, files: dict[str, bytes]) -> tuple[Path, Path]:
    out_dir = Path(out_dir).resolve()
    dist_archive = out_dir / f"reuse-before-build-dist-v{version}.zip"
    manifest_file = out_dir / "manifest.json"
    for path in (dist_archive, manifest_file):
        if path.exists() or path.is_symlink():
            raise ValueError(f"产物已存在，拒绝覆盖：{path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        dist_archive,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=6,
    ) as zf:
        for rel, raw in sorted(files.items()):
            info = zipfile.ZipInfo(filename=f"dist/{rel}", date_time=ZIP_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)

    manifest_file.write_bytes(files["manifest.json"])
    return dist_archive, manifest_file


def build_dist_assets(version: str, out_dir: Path) -> tuple[Path, Path]:
    """编译全量宿主产物并写出确定性 dist zip 与顶层 manifest.json。"""
    out_dir = Path(out_dir).resolve()
    dist_archive = out_dir / f"reuse-before-build-dist-v{version}.zip"
    manifest_file = out_dir / "manifest.json"
    for path in (dist_archive, manifest_file):
        if path.exists() or path.is_symlink():
            raise ValueError(f"产物已存在，拒绝覆盖：{path}")

    files = _compile_dist_files()
    return _write_dist_assets(version, out_dir, files)


def build(version: str, out_dir: Path) -> list[Path]:
    out_dir = Path(out_dir).resolve()
    ensure_release_policy(version)
    archive = out_dir / f"reuse-before-build-v{version}.zip"
    dist_archive = out_dir / f"reuse-before-build-dist-v{version}.zip"
    manifest_file = out_dir / "manifest.json"
    doc = out_dir / "integration-seam.md"
    sums = out_dir / "SHA256SUMS"
    for path in (archive, dist_archive, manifest_file, doc, sums):
        if path.exists() or path.is_symlink():
            raise ValueError(f"产物已存在，拒绝覆盖：{path}")

    seam_src = ROOT / "references" / "integration-seam.md"
    if not seam_src.is_file():
        raise ValueError(f"缺少发布文档：{seam_src}")

    compiled_files = _compile_dist_files()

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_skill_archive(version, archive)

    _write_dist_assets(version, out_dir, compiled_files)
    shutil.copyfile(seam_src, doc)

    hashed = (archive, dist_archive, manifest_file, doc)
    sums.write_text(
        "".join(f"{sha256_file(path)}  {path.name}\n" for path in hashed),
        encoding="utf-8",
        newline="\n",
    )
    return [archive, dist_archive, manifest_file, doc, sums]


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    parser = argparse.ArgumentParser(description="生成可校验的 vendor 与 dist 发布包")
    parser.add_argument("--version", default="", help="默认读 SKILL.md 的 version")
    parser.add_argument("--out-dir", default="dist", help="产物目录，默认 dist")
    args = parser.parse_args(argv)

    try:
        version = args.version.strip() or read_version()
        if not re.fullmatch(r"[0-9][0-9A-Za-z._-]*", version):
            print(f"版本号不合法：{version!r}", file=sys.stderr)
            return 2
        assets = build(version, Path(args.out_dir))
    except ValueError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print(f"打包命令失败：{exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"写发布包失败：{exc}", file=sys.stderr)
        return 1

    for path in assets:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
