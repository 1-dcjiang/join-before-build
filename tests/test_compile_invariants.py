from __future__ import annotations

from dataclasses import replace
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from compiler.budgets import BudgetOverflowError
from compiler.canonical import (
    SKILL_USER_SCRIPTS,
    block_hash,
    extract_invariants_inner,
    load_canonical,
    parse_frontmatter,
)
from compiler.compile import (
    DIST_MARKER,
    compile_all,
    compile_host,
    validate_safe_out_dir,
    verify_disk_matches,
    write_output,
)
from compiler.manifest import DEFAULT_TIMESTAMP, deterministic_timestamp
from compiler.renderers import agents_md, cursor_mdc, skill_dir

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_SCHEMA_PATH = ROOT / "contracts" / "manifest.schema.json"
VERIFY_SCRIPT = ROOT / "scripts" / "verify_localized.py"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PREF_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


class TestCompileInvariants(unittest.TestCase):
    """门禁 2 + 3：全量产物含完整 INVARIANTS、预算合规、frontmatter 合法、可复现且可检测漂移。"""

    @classmethod
    def setUpClass(cls):
        cls.sources = load_canonical(ROOT)
        cls.schema = json.loads(MANIFEST_SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.result = compile_all(ROOT)

    def test_all_hosts_compile_without_failures_or_degradation(self):
        self.assertEqual(self.result.failures, [])
        self.assertEqual(self.result.degraded_hosts, [])
        self.assertEqual(
            len(self.result.manifest["entries"]),
            len(self.sources.registry["hosts"]),
        )

    def test_manifest_conforms_to_frozen_schema(self):
        manifest = self.result.manifest
        self.assertEqual(
            set(manifest.keys()),
            set(self.schema["required"]),
        )
        self.assertEqual(manifest["version"], 1)
        self.assertRegex(manifest["canonical_digest"], PREF_SHA256_RE)

        entry_schema = self.schema["properties"]["entries"]["items"]
        required_keys = set(entry_schema["required"])
        allowed_keys = set(entry_schema["properties"].keys())

        for entry in manifest["entries"]:
            with self.subTest(slug=entry["slug"]):
                self.assertFalse(required_keys - set(entry.keys()))
                self.assertFalse(set(entry.keys()) - allowed_keys)
                self.assertRegex(entry["sha256"], SHA256_RE)
                self.assertRegex(entry["invariants_digest"], PREF_SHA256_RE)
                self.assertIsInstance(entry["trimmed"], list)

                budget = entry["budget"]
                self.assertEqual(set(budget.keys()), {"unit", "field", "limit", "used"})
                self.assertLessEqual(
                    budget["used"],
                    budget["limit"],
                    f"{entry['slug']} 超出预算：{budget}",
                )

    def test_invariants_block_is_byte_identical_in_every_artifact(self):
        valid_digests = {
            f"sha256:{self.sources.en_invariants_sha256}",
            f"sha256:{self.sources.zh_invariants_sha256}",
        }
        for entry in self.result.manifest["entries"]:
            rel = entry["path"].removeprefix("dist/")
            text = self.result.files[rel].decode("utf-8")
            with self.subTest(slug=entry["slug"], path=entry["path"]):
                inner = extract_invariants_inner(text)
                digest = f"sha256:{block_hash(inner)}"
                self.assertIn(digest, valid_digests)
                self.assertEqual(digest, entry["invariants_digest"])
                if digest == f"sha256:{self.sources.en_invariants_sha256}":
                    self.assertIn(self.sources.en_invariants_block, text)
                else:
                    self.assertIn(self.sources.zh_invariants_block, text)

    def test_frontmatter_valid_for_frontmatter_variants(self):
        for entry in self.result.manifest["entries"]:
            if entry["variant"] in {"skill_dir", "cursor_mdc"}:
                with self.subTest(slug=entry["slug"], variant=entry["variant"]):
                    self.assertTrue(entry["frontmatter_valid"])
                    rel = entry["path"].removeprefix("dist/")
                    text = self.result.files[rel].decode("utf-8")
                    fm = parse_frontmatter(text)
                    self.assertIsNotNone(fm)
                    assert fm is not None
                    self.assertLessEqual(len(fm["description"]), 500)

    def test_all_six_variants_pass_independent_verify_localized(self):
        """每种变体抽检至少一个真实产物，独立校验脚本 verify_localized.py 必须 PASS。"""
        tmp = Path(tempfile.mkdtemp(prefix="rbb_verify_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        write_output(tmp, self.result.files)

        seen_variants: set[str] = set()
        for entry in self.result.manifest["entries"]:
            variant = entry["variant"]
            if variant in seen_variants:
                continue
            seen_variants.add(variant)
            rel = entry["path"].removeprefix("dist/")
            target = tmp / Path(rel)
            if variant == "skill_dir":
                # Class A ships verbatim canonical SKILL.md; verify via packaged verify_localized.py with NO --compact.
                self.assertEqual(
                    target.read_text(encoding="utf-8"),
                    self.sources.skill_md,
                )
                with self.subTest(slug=entry["slug"], variant=variant):
                    proc = subprocess.run(
                        [
                            sys.executable,
                            str(target.parent / "scripts" / "verify_localized.py"),
                            str(target),
                            "--canonical",
                        ],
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
                        f"{entry['slug']} ({variant}) 未通过 verify_localized.py：\n{proc.stdout}\n{proc.stderr}",
                    )
                    self.assertIn("PASS", proc.stdout)
                continue
            with self.subTest(slug=entry["slug"], variant=variant):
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
                    f"{entry['slug']} ({variant}) 未通过 verify_localized.py：\n{proc.stdout}\n{proc.stderr}",
                )
                self.assertIn("PASS", proc.stdout)

        self.assertEqual(
            seen_variants,
            {"skill_dir", "agents_md", "claude_md", "cursor_mdc", "chat_prompt", "system_prompt"},
        )

    def test_tight_budget_trims_only_examples_and_preserves_invariants(self):
        agents_entry = next(
            e for e in self.result.manifest["entries"] if e["slug"] == "agents-md"
        )
        self.assertIn("worked-examples", agents_entry["trimmed"])
        self.assertLessEqual(agents_entry["budget"]["used"], agents_entry["budget"]["limit"])

    def test_impossible_budget_fails_and_degrades_to_class_c(self):
        impossible_host = {
            "slug": "tiny-host",
            "name": "Tiny Host",
            "class": "B",
            "target": "AGENTS.md",
            "variant": "agents_md",
            "lang": "en",
            "budget": {"unit": "chars", "field": "file", "limit": 200},
            "verified_at": "2026-12-25",
            "source_url": "https://example.com",
            "doc_anchor": "b-类规则文件对照",
        }
        compiled = compile_host(impossible_host, self.sources)
        self.assertTrue(compiled.degraded)
        self.assertIsNotNone(compiled.error)
        self.assertEqual(compiled.entry["effective_class"], "C")
        self.assertEqual(compiled.entry["variant"], "chat_prompt")
        self.assertEqual(
            compiled.entry["invariants_digest"],
            f"sha256:{self.sources.zh_invariants_sha256}",
        )
        # compile_all must report failure loudly rather than silently succeeding.
        res = compile_all(ROOT, hosts_override=[impossible_host])
        self.assertEqual(res.degraded_hosts, ["tiny-host"])
        self.assertEqual(len(res.failures), 1)
        self.assertIn("degrade to class C", res.failures[0])
        self.assertTrue(issubclass(BudgetOverflowError, ValueError))

    def test_deterministic_and_detects_hand_edited_dist_drift(self):
        second = compile_all(ROOT)
        self.assertEqual(self.result.files, second.files)

        tmp = Path(tempfile.mkdtemp(prefix="rbb_dist_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        write_output(tmp, self.result.files)
        self.assertEqual(verify_disk_matches(tmp, self.result.files), [])

        # Tamper with one compiled artifact and ensure drift is caught.
        tampered = tmp / "codex" / "AGENTS.md"
        tampered.write_text("tampered\n", encoding="utf-8")
        diffs = verify_disk_matches(tmp, self.result.files)
        self.assertEqual(diffs, ["content drift in " + tmp.name + "/: codex/AGENTS.md"])

    def test_cli_check_exits_zero(self):
        proc = subprocess.run(
            [sys.executable, "-m", "compiler.compile", "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)

    def test_refuses_unsafe_out_dir_without_deleting(self):
        for bad_arg in (".", ".."):
            with self.subTest(out_dir=bad_arg):
                proc = subprocess.run(
                    [sys.executable, "-m", "compiler.compile", "--out-dir", bad_arg],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                    timeout=60,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn("FAIL", proc.stderr)
                self.assertTrue((ROOT / "SKILL.md").is_file())

        nonempty = Path(tempfile.mkdtemp(prefix="rbb_nonempty_"))
        self.addCleanup(shutil.rmtree, nonempty, True)
        sentinel = nonempty / "keep.txt"
        sentinel.write_text("do not delete", encoding="utf-8")

        with self.assertRaises(ValueError):
            validate_safe_out_dir(nonempty, ROOT)
        with self.assertRaises(ValueError):
            write_output(nonempty, self.result.files)
        proc = subprocess.run(
            [sys.executable, "-m", "compiler.compile", "--out-dir", str(nonempty)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "do not delete")

        # Home dir, filesystem root, and .git-containing dir must also be refused.
        with self.assertRaises(ValueError):
            validate_safe_out_dir(Path.home(), ROOT)
        with self.assertRaises(ValueError):
            validate_safe_out_dir(Path(ROOT.resolve().anchor), ROOT)
        git_parent = Path(tempfile.mkdtemp(prefix="rbb_gitdir_"))
        self.addCleanup(shutil.rmtree, git_parent, True)
        (git_parent / ".git").mkdir()
        with self.assertRaises(ValueError):
            validate_safe_out_dir(git_parent, ROOT)

        # Fresh dir gets DIST_MARKER (not in manifest.json) and can be re-written safely.
        safe_out = Path(tempfile.mkdtemp(prefix="rbb_safe_out_"))
        self.addCleanup(shutil.rmtree, safe_out, True)
        write_output(safe_out, self.result.files)
        self.assertTrue((safe_out / DIST_MARKER).is_file())
        self.assertNotIn(DIST_MARKER, self.result.files)
        manifest_text = (safe_out / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn(DIST_MARKER, manifest_text)
        write_output(safe_out, self.result.files)
        self.assertEqual(verify_disk_matches(safe_out, self.result.files), [])

    def test_non_skill_summaries_include_six_dimensions_and_verdict_thresholds(self):
        dimensions = ("activity", "responsiveness", "license", "contribution", "fit", "quality")
        for entry in self.result.manifest["entries"]:
            if entry["variant"] == "skill_dir":
                continue
            rel = entry["path"].removeprefix("dist/")
            text = self.result.files[rel].decode("utf-8")
            with self.subTest(slug=entry["slug"], variant=entry["variant"]):
                for dim in dimensions:
                    self.assertIn(dim, text)
                self.assertIn("0-12" if "0-12" in text else "0–12", text)
                for verdict in ("Join", "Extend", "Fork", "Build"):
                    self.assertIn(verdict, text)
                self.assertIn("不可复用原因 / Not reusable because:", text)

    def test_agents_md_rejects_traversal_and_sanitizes_descriptive_labels(self):
        for bad_target in (
            "../../outside.md",
            "sub/../../outside.md",
            "/etc/passwd",
            "C:\\evil.md",
            "dir\\evil.md",
            "C:evil.md",
            "foo\0bar.md",
        ):
            with self.subTest(bad_target=bad_target):
                with self.assertRaises(ValueError):
                    agents_md._target_relpath(bad_target)

        self.assertEqual(
            agents_md._target_relpath("Agent / Workflow → System Prompt"),
            "AGENTS.md",
        )
        self.assertEqual(agents_md._target_relpath("*.md"), "AGENTS.md")
        self.assertEqual(
            agents_md._target_relpath(".github/copilot-instructions.md"),
            ".github/copilot-instructions.md",
        )

    def test_cursor_mdc_validation_quoting_and_target(self):
        self.assertFalse(
            cursor_mdc.validate_mdc_frontmatter(
                "---\ndescription: valid desc\nglobs: [\"**/*\"]\nalwaysApply: banana\n---\n"
            )
        )
        self.assertFalse(
            cursor_mdc.validate_mdc_frontmatter(
                "---\ndescription: valid desc\nglobs:\nalwaysApply: true\n---\n"
            )
        )
        self.assertTrue(
            cursor_mdc.validate_mdc_frontmatter(
                "---\ndescription: valid desc\nglobs: [\"**/*\"]\nalwaysApply: false\n---\n"
            )
        )

        tricky_desc = 'Check: #1 "rule" first\nsecond line'
        tricky_sources = replace(self.sources, description=tricky_desc)
        custom_host = {
            "slug": "cursor-custom",
            "name": "Cursor Custom",
            "class": "B",
            "target": ".cursor/rules/custom.mdc",
            "variant": "cursor_mdc",
            "lang": "en",
            "budget": {"unit": "chars", "field": "description", "limit": 500},
            "verified_at": "2026-12-25",
            "source_url": "https://cursor.com",
            "doc_anchor": "b-类规则文件对照",
        }
        rendered = cursor_mdc.render(custom_host, tricky_sources)
        self.assertTrue(rendered.frontmatter_valid)
        self.assertEqual(rendered.primary_relpath, ".cursor/rules/custom.mdc")
        fm = parse_frontmatter(rendered.sections[0].content)
        self.assertIsNotNone(fm)
        assert fm is not None
        self.assertEqual(fm["description"], 'Check: #1 "rule" first second line')

        wildcard_host = {**custom_host, "target": "*.mdc"}
        self.assertEqual(
            cursor_mdc.render(wildcard_host, self.sources).primary_relpath,
            ".cursor/rules/reuse-before-build.mdc",
        )
        with self.assertRaises(ValueError):
            cursor_mdc.render({**custom_host, "target": "../../evil.mdc"}, self.sources)

    def test_description_budget_overflow_degrades_cleanly_without_crashing(self):
        for variant, target in (
            ("cursor_mdc", ".cursor/rules/reuse-before-build.mdc"),
            ("skill_dir", ".claude/skills/reuse-before-build/"),
        ):
            host = {
                "slug": f"tiny-{variant}",
                "name": f"Tiny {variant}",
                "class": "B" if variant == "cursor_mdc" else "A",
                "target": target,
                "variant": variant,
                "lang": "en",
                "budget": {"unit": "chars", "field": "description", "limit": 50},
                "verified_at": "2026-12-25",
                "source_url": "https://example.com",
                "doc_anchor": "b-类规则文件对照",
            }
            with self.subTest(variant=variant):
                compiled = compile_host(host, self.sources)
                self.assertTrue(compiled.degraded)
                self.assertIsNotNone(compiled.error)
                self.assertEqual(compiled.entry["effective_class"], "C")
                self.assertEqual(compiled.entry["variant"], "chat_prompt")
                self.assertEqual(compiled.entry["budget"]["field"], "custom_instructions")
                self.assertGreater(compiled.entry["budget"]["used"], 50)

    def test_invalid_frontmatter_records_failure(self):
        bad_sources = replace(self.sources, description="")
        cursor_host = next(
            h for h in self.sources.registry["hosts"] if h["variant"] == "cursor_mdc"
        )
        res = compile_all(ROOT, hosts_override=[cursor_host])
        self.assertEqual(res.failures, [])

        compiled = compile_host(cursor_host, bad_sources)
        self.assertFalse(compiled.entry["frontmatter_valid"])
        self.assertIsNotNone(compiled.error)

    def test_chat_prompt_companion_files_never_exceed_host_budget(self):
        chatgpt_entry = next(
            e for e in self.result.manifest["entries"] if e["slug"] == "chatgpt"
        )
        self.assertEqual(len(chatgpt_entry["files"]), 1)
        for file_rec in chatgpt_entry["files"]:
            rel = file_rec["path"].removeprefix("dist/")
            text = self.result.files[rel].decode("utf-8")
            self.assertLessEqual(len(text), 1500, f"{file_rec['path']} exceeded 1500 chars")

        claude_ai_entry = next(
            e for e in self.result.manifest["entries"] if e["slug"] == "claude-ai"
        )
        self.assertEqual(len(claude_ai_entry["files"]), 2)
        for file_rec in claude_ai_entry["files"]:
            rel = file_rec["path"].removeprefix("dist/")
            text = self.result.files[rel].decode("utf-8")
            self.assertLessEqual(len(text), 4000, f"{file_rec['path']} exceeded 4000 chars")

    def test_manifest_deterministic_timestamp_handles_invalid_and_nested_dirs(self):
        nested = Path(tempfile.mkdtemp(prefix="rbb_nogit_"))
        self.addCleanup(shutil.rmtree, nested, True)

        for bad_epoch in ("²", "999999999999999999999", "-5"):
            with self.subTest(bad_epoch=bad_epoch):
                with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": bad_epoch}):
                    self.assertEqual(deterministic_timestamp(nested), DEFAULT_TIMESTAMP)

        with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "1735084800"}):
            self.assertEqual(deterministic_timestamp(nested), "2024-12-25T00:00:00Z")

        # Subdirectory inside ROOT without its own .git must not climb into ROOT/.git.
        subdir = ROOT / "compiler"
        with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": ""}):
            self.assertEqual(deterministic_timestamp(subdir), DEFAULT_TIMESTAMP)

    def test_skill_dir_bundles_only_standalone_user_scripts(self):
        claude_host = next(
            h for h in self.sources.registry["hosts"] if h["variant"] == "skill_dir"
        )
        rendered = skill_dir.render(claude_host, self.sources)
        bundled_scripts = sorted(
            k.removeprefix("skill/scripts/")
            for k in rendered.extra_files
            if k.startswith("skill/scripts/")
        )
        self.assertEqual(bundled_scripts, sorted(SKILL_USER_SCRIPTS))
        for excluded in (
            "build_evidence.py",
            "export_web_hosts.py",
            "full_verify.py",
            "make_release_bundle.py",
        ):
            self.assertNotIn(f"skill/scripts/{excluded}", rendered.extra_files)

    def test_parse_frontmatter_bom_and_multiline_block_scalars(self):
        folded = (
            "\ufeff---\n"
            "name: test-skill\n"
            "description: >\n"
            "  First line of description\n"
            "  second line of description\n"
            "---\n"
            "body\n"
        )
        fm_folded = parse_frontmatter(folded)
        self.assertIsNotNone(fm_folded)
        assert fm_folded is not None
        self.assertEqual(
            fm_folded["description"],
            "First line of description second line of description",
        )

        literal = (
            "\ufeff---\n"
            "name: test-skill\n"
            "description: |\n"
            "  Line one\n"
            "  Line two\n"
            "---\n"
        )
        fm_literal = parse_frontmatter(literal)
        self.assertIsNotNone(fm_literal)
        assert fm_literal is not None
        self.assertEqual(fm_literal["description"], "Line one\nLine two")

    def test_canonical_digest_tracks_shipped_scripts(self):
        tmp_repo = Path(tempfile.mkdtemp(prefix="rbb_canon_"))
        self.addCleanup(shutil.rmtree, tmp_repo, True)
        for fname in (
            "SKILL.md",
            "localization.contract.json",
            "prompt-digests.json",
            "hosts.registry.json",
        ):
            shutil.copy2(ROOT / fname, tmp_repo / fname)
        shutil.copytree(ROOT / "references", tmp_repo / "references")
        shutil.copytree(ROOT / "scripts", tmp_repo / "scripts")

        before = load_canonical(tmp_repo).canonical_digest
        target_script = tmp_repo / "scripts" / "repo_scan.py"
        target_script.write_text(
            target_script.read_text(encoding="utf-8") + "\n# digest probe\n",
            encoding="utf-8",
        )
        after = load_canonical(tmp_repo).canonical_digest
        self.assertNotEqual(before, after)

    def test_compiled_bcd_artifacts_include_v1310_to_v1315_disciplines(self):
        """A3646 #8: B/C(EN+ZH)/D 编译产物必须同步对口门禁、none fit、2-4 英文词自重试、快速档直出可运行代码。"""
        checked = {"B": 0, "C-en": 0, "C-zh": 0, "D": 0}
        for entry in self.result.manifest["entries"]:
            host_class = entry["class"]
            if host_class not in {"B", "C", "D"}:
                continue
            for file_rec in entry["files"]:
                rel = file_rec["path"].removeprefix("dist/")
                text = self.result.files[rel].decode("utf-8")
                is_zh = rel.endswith(".zh.md")
                bucket = ("C-zh" if is_zh else "C-en") if host_class == "C" else host_class
                checked[bucket] += 1
                with self.subTest(slug=entry["slug"], bucket=bucket, rel=rel):
                    if is_zh:
                        # Fit gate
                        self.assertIn("对口", text)
                        self.assertIn("同核心任务", text)
                        self.assertIn("输入输出", text)
                        self.assertIn("单泛词不算", text)
                        # Reused: none fit (never unverified after search)
                        self.assertIn("无对口", text)
                        self.assertIn("none fit", text)
                        self.assertIn("禁unverified", text)
                        # 2-4 English keywords + self-retry
                        self.assertIn("2-4英文", text)
                        self.assertIn("动作+格式", text)
                        self.assertIn("重试1次", text)
                        self.assertIn("不问用户", text)
                        # Quick-lane runnable code right below 3 lines
                        self.assertIn("下方直出可运行代码", text)
                        self.assertIn("不停计划/未找到", text)
                    else:
                        low = text.lower()
                        # Fit gate
                        self.assertIn("fit gate", low)
                        self.assertIn("same core task", low)
                        self.assertIn("input/output", low)
                        self.assertIn("generic word", low)
                        # Reused: none fit (never unverified after search)
                        self.assertIn("Reused: none fit (<N> results checked)", text)
                        self.assertIn("never", low)
                        self.assertIn("unverified", low)
                        # 2-4 English keywords + self-retry
                        self.assertIn("2–4 English technical words", text)
                        self.assertIn("operation+format", text)
                        self.assertIn("self-retry once", low)
                        self.assertIn("English synonyms", text)
                        self.assertIn("never ask user", low)
                        # Quick-lane runnable code right below 3 lines
                        self.assertIn("complete runnable code right below", low)
                        self.assertIn("same reply", low)
                        self.assertIn('"not found"', text)

        for bucket, count in checked.items():
            self.assertGreater(count, 0, f"expected at least one compiled artifact for {bucket}")


if __name__ == "__main__":
    unittest.main()
