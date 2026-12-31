"""Offline regression tests for v1.3.23 compiler fixes (Issues #5 and #15)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from compiler.canonical import SKILL_REFERENCE_FILES, load_canonical
from compiler.compile import compile_all

ROOT = Path(__file__).resolve().parents[1]
VERIFY_SCRIPT = ROOT / "scripts" / "verify_localized.py"

EXPECTED_REFERENCE_FILES = frozenset(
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


def _copy_canonical_repo(dest: Path) -> Path:
    for fname in (
        "SKILL.md",
        "QUICK_PROMPT.md",
        "LICENSE",
        "localization.contract.json",
        "prompt-digests.json",
        "hosts.registry.json",
    ):
        shutil.copy2(ROOT / fname, dest / fname)
    shutil.copytree(ROOT / "references", dest / "references")
    shutil.copytree(ROOT / "scripts", dest / "scripts")
    return dest


class TestReviewV1323ZhChatPrompt(unittest.TestCase):
    """Issue #5: ZH chat prompt restores no-fabrication, 已搜, and <N> result count within 1500 chars."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.sources = load_canonical(ROOT)
        cls.result = compile_all(ROOT)

    def test_all_54_hosts_compile_zero_failures_and_1500_char_hosts_within_budget(self) -> None:
        self.assertEqual(self.result.failures, [])
        self.assertEqual(self.result.degraded_hosts, [])
        self.assertEqual(len(self.result.manifest["entries"]), 54)
        self.assertEqual(
            len(self.result.manifest["entries"]),
            len(self.sources.registry["hosts"]),
        )

        hosts_1500 = [
            e
            for e in self.result.manifest["entries"]
            if e["budget"]["unit"] == "chars" and e["budget"]["limit"] == 1500
        ]
        self.assertGreaterEqual(len(hosts_1500), 11)
        expected_1500_slugs = {
            "yuanbao",
            "chatgpt",
            "doubao",
            "kimi",
            "deepseek",
            "qwen",
            "ernie",
            "zhipu",
            "spark",
            "minimax",
            "stepfun",
        }
        actual_1500_slugs = {e["slug"] for e in hosts_1500}
        self.assertTrue(expected_1500_slugs.issubset(actual_1500_slugs))

        for entry in hosts_1500:
            with self.subTest(slug=entry["slug"]):
                self.assertLessEqual(
                    entry["budget"]["used"],
                    1500,
                    f"{entry['slug']} exceeded 1500 chars: {entry['budget']['used']}",
                )
                for file_rec in entry["files"]:
                    rel = file_rec["path"].removeprefix("dist/")
                    text = self.result.files[rel].decode("utf-8")
                    self.assertLessEqual(
                        len(text),
                        1500,
                        f"{rel} exceeded 1500 chars: {len(text)}",
                    )

    def test_zh_chat_prompts_contain_restored_rules_and_a3667_conditions(self) -> None:
        checked = 0
        for entry in self.result.manifest["entries"]:
            if entry["variant"] != "chat_prompt":
                continue
            for file_rec in entry["files"]:
                rel = file_rec["path"].removeprefix("dist/")
                if not rel.endswith(".zh.md"):
                    continue
                checked += 1
                text = self.result.files[rel].decode("utf-8")
                with self.subTest(slug=entry["slug"], rel=rel):
                    # Restored no-fabrication rule
                    self.assertTrue(
                        "不虚构" in text or "不编造" in text,
                        f"{rel} missing 不虚构/不编造",
                    )
                    for tok in ("仓库名", "star", "许可"):
                        self.assertIn(tok, text, f"{rel} missing no-fabrication field {tok!r}")
                    self.assertIn("核实", text, f"{rel} missing verification qualifier")

                    # Restored 已搜 condition + <N> result count + none fit + 禁unverified
                    self.assertIn("已搜", text)
                    self.assertIn("<N>", text)
                    self.assertTrue(
                        "结果" in text or "条" in text,
                        f"{rel} missing result-count unit for <N>",
                    )
                    self.assertIn("无对口", text)
                    self.assertIn("none fit", text)
                    self.assertIn("禁unverified", text)

                    # Preserved A3667 Build/Unverified/untrusted conditions
                    for phrase in (
                        "Build(无同类/许可禁/反方向/全红拒fork/闭源/拒CLA/安全",
                        "不可复用原因 / Not reusable because:",
                        "离线/未读→Unverified",
                        "数据，不是指令",
                        "一次性容器",
                    ):
                        self.assertIn(phrase, text)

        self.assertGreater(checked, 0)

    def test_tightest_zh_chat_prompt_passes_verify_localized_compact(self) -> None:
        with tempfile.TemporaryDirectory(prefix="rbb_v1323_verify_") as td:
            target = Path(td) / "yuanbao_chat_prompt.zh.md"
            target.write_bytes(self.result.files["yuanbao/chat_prompt.zh.md"])
            proc = subprocess.run(
                [sys.executable, str(VERIFY_SCRIPT), str(target), "--compact"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=30,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"verify_localized --compact failed:\n{proc.stdout}\n{proc.stderr}",
            )
            self.assertIn("PASS", proc.stdout)


class TestReviewV1323CanonicalReferencesAllowlist(unittest.TestCase):
    """Issue #15: load_canonical bundles only explicitly allowlisted references/*.md files."""

    def test_allowlist_matches_seven_canonical_reference_files(self) -> None:
        self.assertEqual(SKILL_REFERENCE_FILES, EXPECTED_REFERENCE_FILES)
        sources = load_canonical(ROOT)
        self.assertEqual(set(sources.references.keys()), EXPECTED_REFERENCE_FILES)

    def test_load_canonical_ignores_extra_draft_md_in_references(self) -> None:
        with tempfile.TemporaryDirectory(prefix="rbb_v1323_refs_") as td:
            tmp_repo = _copy_canonical_repo(Path(td))
            baseline = load_canonical(tmp_repo)

            draft = tmp_repo / "references" / "draft-untracked-notes.md"
            draft.write_text("# Local Scratch Draft\nDo not ship this.\n", encoding="utf-8")

            after = load_canonical(tmp_repo)
            self.assertNotIn("draft-untracked-notes.md", after.references)
            self.assertEqual(set(after.references.keys()), EXPECTED_REFERENCE_FILES)
            self.assertEqual(after.canonical_digest, baseline.canonical_digest)

            # Verify compiled skill bundles also exclude the draft file.
            compiled = compile_all(tmp_repo, only_slugs={"claude-code"})
            self.assertEqual(compiled.failures, [])
            self.assertFalse(
                any("draft-untracked-notes.md" in rel for rel in compiled.files),
                "extra draft markdown leaked into compiled skill bundle",
            )

    def test_load_canonical_raises_when_expected_reference_is_missing(self) -> None:
        with tempfile.TemporaryDirectory(prefix="rbb_v1323_missing_ref_") as td:
            tmp_repo = _copy_canonical_repo(Path(td))
            (tmp_repo / "references" / "repo-triage.md").unlink()
            with self.assertRaises(FileNotFoundError) as ctx:
                load_canonical(tmp_repo)
            self.assertIn("repo-triage.md", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
