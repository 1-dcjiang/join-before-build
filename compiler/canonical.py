"""Read-only loader for canonical join-before-build sources."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

INVARIANTS_BEGIN = "RBB:INVARIANTS:BEGIN"
INVARIANTS_END = "RBB:INVARIANTS:END"
SKILL_USER_SCRIPTS = ("repo_scan.py", "verify_localized.py", "prompt_digest.py")
SKILL_REFERENCE_FILES: frozenset[str] = frozenset(
    {
        "contribution-protocol.md",
        "discovery-playbook.md",
        "host-adapters.md",
        "integration-seam.md",
        "repo-triage.md",
        "worked-examples.md",
        "zh-guide.md",
    }
)
_BLOCK_SCALAR_RE = re.compile(r"^([>|])(?:[0-9]*[+-]?|[+-]?[0-9]*)(?:\s+#.*)?$")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*$")


@dataclass(frozen=True)
class CanonicalSources:
    root: Path
    version: str
    description: str
    skill_md: str
    zh_guide_md: str
    en_invariants_inner: str
    en_invariants_block: str
    en_invariants_sha256: str
    zh_invariants_inner: str
    zh_invariants_block: str
    zh_invariants_sha256: str
    canonical_digest: str
    references: dict[str, str]
    scripts: dict[str, str]
    contract_json: str
    prompt_digests_json: str
    registry: dict


def normalize_lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def sha256_text(text: str) -> str:
    return hashlib.sha256(normalize_lf(text).encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def block_hash(inner: str) -> str:
    norm = "\n".join(line.rstrip() for line in normalize_lf(inner).strip().splitlines())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def verify_invariants_intact(text: str, expected_digest: str) -> None:
    inner = extract_invariants_inner(text)
    actual_digest = f"sha256:{block_hash(inner)}"
    if actual_digest != expected_digest:
        msg = f"invariants digest mismatch: got {actual_digest}, expected {expected_digest}"
        raise ValueError(msg)


def _unquote_yaml_scalar(value: str) -> str:
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        try:
            parsed = json.loads(value)
            if isinstance(parsed, str):
                return parsed
        except json.JSONDecodeError:
            pass
        return value[1:-1]
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def _parse_block_scalar(lines: list[str], start: int, style: str) -> tuple[str, int]:
    raw_block: list[str] = []
    idx = start
    while idx < len(lines):
        ln = lines[idx]
        if not ln.strip():
            raw_block.append("")
            idx += 1
        elif ln.startswith((" ", "\t")):
            raw_block.append(ln)
            idx += 1
        else:
            break

    while raw_block and not raw_block[-1].strip():
        raw_block.pop()

    non_empty = [ln for ln in raw_block if ln.strip()]
    if not non_empty:
        return "", idx

    min_indent = min(len(ln) - len(ln.lstrip(" \t")) for ln in non_empty)
    stripped = [ln[min_indent:] if ln.strip() else "" for ln in raw_block]

    if style == "|":
        return "\n".join(stripped), idx

    paragraphs: list[str] = []
    current: list[str] = []
    for ln in stripped:
        if not ln.strip():
            if current:
                paragraphs.append(" ".join(current))
                current = []
        else:
            current.append(ln.strip())
    if current:
        paragraphs.append(" ".join(current))
    return "\n".join(paragraphs), idx


def parse_frontmatter(text: str) -> dict[str, str] | None:
    lines = normalize_lf(text.lstrip("\ufeff")).splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    end_idx = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end_idx is None:
        return None

    fm_lines = lines[1:end_idx]
    data: dict[str, str] = {}
    idx = 0
    while idx < len(fm_lines):
        line = fm_lines[idx]
        if not line.strip() or line.lstrip().startswith("#"):
            idx += 1
            continue
        if ":" in line and not line.startswith((" ", "\t")):
            key, val = line.split(":", 1)
            key = key.strip()
            v = val.strip()
            block_match = _BLOCK_SCALAR_RE.match(v)
            if block_match:
                parsed, idx = _parse_block_scalar(fm_lines, idx + 1, block_match.group(1))
                data[key] = parsed
                continue
            if not v.startswith(('"', "'", "[", "{")):
                cont: list[str] = []
                j = idx + 1
                while j < len(fm_lines) and (
                    not fm_lines[j].strip() or fm_lines[j].startswith((" ", "\t"))
                ):
                    if fm_lines[j].strip():
                        cont.append(fm_lines[j].strip())
                    j += 1
                if cont:
                    parts = [v, *cont] if v else cont
                    data[key] = " ".join(parts)
                    idx = j
                    continue
            data[key] = _unquote_yaml_scalar(v)
        idx += 1
    return data


def extract_invariants_inner(text: str) -> str:
    """Extract the canonical RBB:INVARIANTS block outside CommonMark fenced code blocks."""
    lines = normalize_lf(text.lstrip("\ufeff")).splitlines()
    fence_char: str | None = None
    fence_len = 0
    fenced: list[bool] = []
    for line in lines:
        if fence_char is None:
            open_match = _FENCE_OPEN_RE.match(line)
            if open_match:
                marker, info = open_match.group(1), open_match.group(2)
                # CommonMark §4.5: backtick fence info strings cannot contain backticks,
                # so inline code spans like ```foo``` do not open a fenced block.
                if marker[0] == "~" or "`" not in info:
                    fence_char = marker[0]
                    fence_len = len(marker)
                    fenced.append(True)
                    continue
            fenced.append(False)
        else:
            fenced.append(True)
            close_match = _FENCE_CLOSE_RE.match(line)
            if close_match:
                marker = close_match.group(1)
                if marker[0] == fence_char and len(marker) >= fence_len:
                    fence_char = None
                    fence_len = 0

    begin_rx = re.compile(rf"^<!--\s*{re.escape(INVARIANTS_BEGIN)}\s*-->$")
    end_rx = re.compile(rf"^<!--\s*{re.escape(INVARIANTS_END)}\s*-->$")

    begins = [i for i, ln in enumerate(lines) if not fenced[i] and begin_rx.match(ln.strip())]
    ends = [i for i, ln in enumerate(lines) if not fenced[i] and end_rx.match(ln.strip())]
    if len(begins) == 0 or len(ends) == 0:
        msg = "Canonical source missing <!-- RBB:INVARIANTS:BEGIN -->...<!-- RBB:INVARIANTS:END -->"
        raise ValueError(msg)
    if len(begins) != 1 or len(ends) != 1 or begins[0] >= ends[0]:
        msg = (
            "Canonical source must contain exactly one non-nested "
            "<!-- RBB:INVARIANTS:BEGIN -->...<!-- RBB:INVARIANTS:END --> block "
            f"(found {len(begins)} BEGIN, {len(ends)} END)"
        )
        raise ValueError(msg)
    return "\n".join(lines[begins[0] + 1 : ends[0]]).strip()


def _compute_canonical_digest(root: Path, files: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix().encode("utf-8")
        content = normalize_lf(path.read_text(encoding="utf-8")).encode("utf-8")
        digest.update(rel + b"\0" + content + b"\0")
    return f"sha256:{digest.hexdigest()}"


def load_canonical(root: Path | None = None) -> CanonicalSources:
    base = (root or ROOT).resolve()
    skill_path = base / "SKILL.md"
    zh_path = base / "references" / "zh-guide.md"
    contract_path = base / "localization.contract.json"
    digests_path = base / "prompt-digests.json"
    registry_path = base / "hosts.registry.json"

    skill_md = normalize_lf(skill_path.read_text(encoding="utf-8"))
    zh_guide_md = normalize_lf(zh_path.read_text(encoding="utf-8"))
    contract_json = normalize_lf(contract_path.read_text(encoding="utf-8"))
    prompt_digests_json = normalize_lf(digests_path.read_text(encoding="utf-8"))
    registry = json.loads(registry_path.read_text(encoding="utf-8"))

    fm = parse_frontmatter(skill_md) or {}
    version = fm.get("version", "")
    description = fm.get("description", "")
    if not version or not description:
        msg = "SKILL.md frontmatter must provide both version and description"
        raise ValueError(msg)

    en_inner = extract_invariants_inner(skill_md)
    en_sha = block_hash(en_inner)
    contract = json.loads(contract_json)
    block = contract.get("block") if isinstance(contract, dict) else None
    raw_sha = block.get("canonical_sha256") if isinstance(block, dict) else None
    expected_sha = raw_sha.strip().lower() if isinstance(raw_sha, str) else ""
    if not expected_sha:
        msg = "localization.contract.json missing non-empty block.canonical_sha256"
        raise ValueError(msg)
    if en_sha != expected_sha:
        msg = (
            f"SKILL.md invariants sha256 ({en_sha}) does not match "
            f"localization.contract.json ({expected_sha})"
        )
        raise ValueError(msg)

    zh_inner = extract_invariants_inner(zh_guide_md)
    zh_sha = block_hash(zh_inner)

    refs_dir = base / "references"
    ref_files: list[Path] = []
    missing_refs: list[str] = []
    for name in sorted(SKILL_REFERENCE_FILES):
        ref_path = refs_dir / name
        if not ref_path.is_file():
            missing_refs.append(name)
        else:
            ref_files.append(ref_path)
    if missing_refs:
        missing_list = ", ".join(missing_refs)
        msg = f"Missing expected canonical reference file(s) in {refs_dir}: {missing_list}"
        raise FileNotFoundError(msg)
    references = {
        p.name: normalize_lf(p.read_text(encoding="utf-8"))
        for p in ref_files
    }
    script_files = sorted(
        (
            p
            for p in (base / "scripts").glob("*.py")
            if p.is_file() and p.name in SKILL_USER_SCRIPTS
        ),
        key=lambda p: p.name,
    )
    scripts = {
        p.name: normalize_lf(p.read_text(encoding="utf-8"))
        for p in script_files
    }

    digest_inputs = [
        skill_path,
        contract_path,
        digests_path,
        registry_path,
        *ref_files,
        *script_files,
    ]
    canonical_digest = _compute_canonical_digest(base, digest_inputs)

    return CanonicalSources(
        root=base,
        version=version,
        description=description,
        skill_md=skill_md,
        zh_guide_md=zh_guide_md,
        en_invariants_inner=en_inner,
        en_invariants_block=f"<!-- {INVARIANTS_BEGIN} -->\n{en_inner}\n<!-- {INVARIANTS_END} -->",
        en_invariants_sha256=en_sha,
        zh_invariants_inner=zh_inner,
        zh_invariants_block=f"<!-- {INVARIANTS_BEGIN} -->\n{zh_inner}\n<!-- {INVARIANTS_END} -->",
        zh_invariants_sha256=zh_sha,
        canonical_digest=canonical_digest,
        references=references,
        scripts=scripts,
        contract_json=contract_json,
        prompt_digests_json=prompt_digests_json,
        registry=registry,
    )
