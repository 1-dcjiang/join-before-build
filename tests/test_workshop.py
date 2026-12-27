from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from workshop.checker import auto_fix_skill, check_skill
from workshop.packager import compile_generic_skill, write_skill_bundle
from workshop.sandbox import run_sandbox
from workshop.scaffold import render_skill_files, scaffold_skill
from workshop.templates import list_templates

ROOT = Path(__file__).resolve().parents[1]


class TestUniversalSkillWorkshop(unittest.TestCase):
    def test_templates_scaffold_strict_check_sandbox_and_pack_end_to_end(self):
        self.assertGreaterEqual(len(list_templates()), 4)

        tmp = Path(tempfile.mkdtemp(prefix="rbb_ws_"))
        self.addCleanup(shutil.rmtree, tmp, True)

        skill_dir, files = scaffold_skill(
            name="Drink Water Reminder",
            goal="Remind the user to hydrate every 30 minutes with a brief check-in",
            out_dir=tmp / "skills",
            template_id="tool-skill",
        )
        self.assertEqual(skill_dir.name, "drink-water-reminder")
        self.assertGreaterEqual(len(files), 4)

        # Strict check must pass with 0 errors and 0 warnings on freshly scaffolded skill.
        report = check_skill(skill_dir, strict=True)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["error_count"], 0)
        self.assertEqual(report["warning_count"], 0)

        # 7-step dry-run sandbox must pass all 7 steps cleanly.
        sbx = run_sandbox(skill_dir, strict=True)
        self.assertTrue(sbx["ok"], sbx)
        self.assertEqual(len(sbx["steps"]), 7)
        self.assertTrue(all(st["status"] in {"pass", "needs_confirm"} for st in sbx["steps"]))

        # Pack to ALL 54 hosts + zip + SHA256SUMS!
        bundle = write_skill_bundle(skill_dir, tmp / "out")
        self.assertGreaterEqual(bundle["manifest"]["host_count"], 54)
        self.assertTrue(Path(bundle["zip_path"]).is_file())
        self.assertTrue(Path(bundle["sha256sums"]).is_file())

        with zipfile.ZipFile(bundle["zip_path"]) as zf:
            names = set(zf.namelist())
            self.assertIn("drink-water-reminder/deepseek-harness/drink-water-reminder/SKILL.md", names)
            self.assertIn("drink-water-reminder/cursor/.cursor/rules/drink-water-reminder.mdc", names)
            self.assertIn("drink-water-reminder/chatgpt/chat_prompt.md", names)
            self.assertIn("drink-water-reminder/dify/system_prompt.md", names)

    def test_strict_mode_auto_fix_and_secret_detection(self):
        tmp = Path(tempfile.mkdtemp(prefix="rbb_ws_bad_"))
        self.addCleanup(shutil.rmtree, tmp, True)

        # Skill with CRLF + missing license + long description (>500) + leaked secret
        bad = tmp / "bad-skill"
        bad.mkdir()
        (bad / "SKILL.md").write_bytes(
            (
                "---\r\n"
                "name: Bad_Name\r\n"
                f"description: {'x' * 520}\r\n"
                "---\r\n"
                "token = 'sk-abcdefghijklmnopqrstuvwxyz123456'\r\n"
            ).encode("utf-8")
        )
        rep = check_skill(bad, strict=True)
        self.assertFalse(rep["ok"])
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("CRLF_LINE_ENDINGS", codes)
        self.assertIn("INVALID_NAME_FORMAT", codes)
        self.assertIn("DESCRIPTION_OVER_DSH_LIMIT", codes)
        self.assertIn("HARDCODED_SECRET", codes)
        self.assertIn("Please fix the following", rep["ai_fix_brief"])

        # Auto-fix cleans CRLF without touching semantic issues.
        actions = auto_fix_skill(bad)
        self.assertIn("normalized CRLF to LF", actions)
        rep2 = check_skill(bad, strict=True)
        self.assertNotIn("CRLF_LINE_ENDINGS", {i["code"] for i in rep2["issues"]})

    def test_cli_sandbox_on_repo_root_skill(self):
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "workshop.cli",
                "sandbox",
                str(ROOT),
                "--hosts",
                "deepseek-harness,claude-code,codex,cursor,dify",
                "--json",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        parsed = json.loads(proc.stdout)
        self.assertTrue(parsed["ok"])
        self.assertEqual(len(parsed["steps"]), 7)

    def test_packager_rejects_invalid_and_traversal_names(self):
        tmp = Path(tempfile.mkdtemp(prefix="rbb_ws_name_"))
        self.addCleanup(shutil.rmtree, tmp, True)

        for idx, bad_name in enumerate(
            [
                "../../escape",
                "/etc/passwd",
                "foo/bar",
                "Bad_Name",
                "has space",
                "a" * 65,
            ]
        ):
            sdir = tmp / f"s{idx}"
            sdir.mkdir()
            (sdir / "SKILL.md").write_text(
                f"---\nname: {bad_name}\ndescription: test\n---\n\n# Test\n",
                encoding="utf-8",
                newline="\n",
            )
            with self.assertRaises(ValueError, msg=f"Expected ValueError for name={bad_name!r}"):
                compile_generic_skill(sdir, hosts=["chatgpt"])
            with self.assertRaises(ValueError, msg=f"Expected ValueError for write_skill_bundle name={bad_name!r}"):
                write_skill_bundle(sdir, tmp / f"out{idx}", hosts=["chatgpt"])

    def test_packager_skips_secrets_binaries_and_symlinks(self):
        tmp = Path(tempfile.mkdtemp(prefix="rbb_ws_sec_"))
        self.addCleanup(shutil.rmtree, tmp, True)

        outside = tmp / "outside_secret.md"
        outside.write_text("TOP SECRET OUTSIDE\n", encoding="utf-8")
        outside_dir = tmp / "outside_dir"
        outside_dir.mkdir()
        (outside_dir / "leak.md").write_text("LEAKED DIR\n", encoding="utf-8")

        sdir = tmp / "safe-skill"
        sdir.mkdir()
        (sdir / "SKILL.md").write_text(
            "---\nname: safe-skill\ndescription: Clean skill\n---\n\n# Safe Skill\n",
            encoding="utf-8",
            newline="\n",
        )
        (sdir / "references").mkdir()
        (sdir / "references" / "guide.md").write_text("# Guide\n", encoding="utf-8")

        # Sensitive files & dirs + binary files that must NEVER be bundled
        (sdir / ".env").write_text("API_KEY=123\n", encoding="utf-8")
        (sdir / ".env.local").write_text("DB_PASS=456\n", encoding="utf-8")
        (sdir / "private.key").write_text("PRIVATE KEY\n", encoding="utf-8")
        (sdir / "cert.PEM").write_text("CERT\n", encoding="utf-8")
        (sdir / "id_rsa").write_text("SSH KEY\n", encoding="utf-8")
        (sdir / "aws_credentials.json").write_text("{}\n", encoding="utf-8")
        (sdir / "my_SECRET_notes.txt").write_text("shh\n", encoding="utf-8")
        (sdir / "token.json").write_text('{"token":"x"}\n', encoding="utf-8")
        (sdir / "service-account-prod.json").write_text("{}\n", encoding="utf-8")
        (sdir / ".mcp.json").write_text("{}\n", encoding="utf-8")
        (sdir / "settings.local.json").write_text("{}\n", encoding="utf-8")
        (sdir / ".npmrc").write_text("//registry/:_authToken=x\n", encoding="utf-8")
        (sdir / ".pypirc").write_text("[pypi]\n", encoding="utf-8")
        (sdir / ".netrc").write_text("machine example\n", encoding="utf-8")
        (sdir / "prod.kubeconfig").write_text("clusters: []\n", encoding="utf-8")
        (sdir / ".ssh").mkdir()
        (sdir / ".ssh" / "config.txt").write_text("Host *\n", encoding="utf-8")
        (sdir / ".git").mkdir()
        (sdir / ".git" / "config.txt").write_text("[core]\n", encoding="utf-8")
        (sdir / "blob.bin").write_bytes(b"\x00\x01\x02\xff")
        (sdir / "disguised.txt").write_bytes(b"hello\x00world")

        symlinks_created = False
        try:
            os.symlink(outside, sdir / "link.md")
            os.symlink(outside_dir, sdir / "linked_dir", target_is_directory=True)
            symlinks_created = True
        except OSError:
            pass

        compiled = compile_generic_skill(sdir, hosts=["deepseek-harness"])
        bundle = write_skill_bundle(sdir, tmp / "out", hosts=["deepseek-harness"])

        bundled_keys = set(compiled["files"].keys())
        self.assertIn("deepseek-harness/safe-skill/SKILL.md", bundled_keys)
        self.assertIn("deepseek-harness/safe-skill/references/guide.md", bundled_keys)

        forbidden_suffixes = (
            ".env",
            ".env.local",
            "private.key",
            "cert.PEM",
            "id_rsa",
            "aws_credentials.json",
            "my_SECRET_notes.txt",
            "token.json",
            "service-account-prod.json",
            ".mcp.json",
            "settings.local.json",
            ".npmrc",
            ".pypirc",
            ".netrc",
            "prod.kubeconfig",
            ".ssh/config.txt",
            ".git/config.txt",
            "blob.bin",
            "disguised.txt",
        )
        for key in bundled_keys:
            for bad in forbidden_suffixes:
                self.assertFalse(key.endswith(bad), f"Sensitive/binary file leaked into files: {key}")
            if symlinks_created:
                self.assertNotIn("link.md", key)
                self.assertNotIn("leak.md", key)

        with zipfile.ZipFile(bundle["zip_path"]) as zf:
            zip_names = set(zf.namelist())
            self.assertIn("safe-skill/deepseek-harness/safe-skill/references/guide.md", zip_names)
            for zname in zip_names:
                for bad in forbidden_suffixes:
                    self.assertFalse(zname.endswith(bad), f"Sensitive/binary file leaked into zip: {zname}")
                if symlinks_created:
                    self.assertNotIn("link.md", zname)
                    self.assertNotIn("leak.md", zname)

    def test_packager_quoted_frontmatter_and_rejects_non_skill_md_file_target(self):
        tmp = Path(tempfile.mkdtemp(prefix="rbb_ws_quote_"))
        self.addCleanup(shutil.rmtree, tmp, True)

        qdir = tmp / "quoted-dir"
        qdir.mkdir()
        (qdir / "SKILL.md").write_text(
            '---\nname: "my-skill"\ndescription: \'Quoted description\'\n---\n\n# My Skill\n',
            encoding="utf-8",
            newline="\n",
        )
        compiled = compile_generic_skill(qdir, hosts=["chatgpt"])
        self.assertEqual(compiled["manifest"]["skill"], "my-skill")
        self.assertEqual(compiled["manifest"]["description"], "Quoted description")

        arbitrary_file = tmp / "notes.md"
        arbitrary_file.write_text("---\nname: fake\ndescription: x\n---\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "SKILL.md"):
            compile_generic_skill(arbitrary_file, hosts=["chatgpt"])

    def test_scaffold_escapes_malicious_goal_without_code_injection(self):
        malicious_goals = [
            "'); import os; os.system('echo pwned'); #",
            '"); import os; os.system("echo pwned"); #',
            'line1\nimport os\n"""triple""" \\ \' "',
        ]
        for goal in malicious_goals:
            slug, files = render_skill_files(
                name="Inject Test",
                goal=goal,
                template_id="tool-skill",
            )
            self.assertEqual(slug, "inject-test")
            script_src = files["scripts/inject_test.py"]
            test_src = files["tests/test_inject_test.py"]

            tree = ast.parse(script_src)
            ast.parse(test_src)

            imported_modules = [
                alias.name
                for node in ast.walk(tree)
                if isinstance(node, ast.Import)
                for alias in node.names
            ]
            self.assertNotIn("os", imported_modules)

            attr_calls = [
                node.func.attr
                for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            ]
            self.assertNotIn("system", attr_calls)

            argparser_calls = [
                node
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "ArgumentParser"
            ]
            self.assertEqual(len(argparser_calls), 1)
            desc_kw = next(kw for kw in argparser_calls[0].keywords if kw.arg == "description")
            self.assertIsInstance(desc_kw.value, ast.Constant)
            self.assertEqual(desc_kw.value.value, " ".join(goal.strip().split()))

    def test_packager_never_silently_truncates_invariant_blocks(self):
        tmp = Path(tempfile.mkdtemp(prefix="rbb_ws_inv_"))
        self.addCleanup(shutil.rmtree, tmp, True)

        # 1. Oversized invariant block must NOT slice invariants or mark budget.ok == True
        for idx, (begin_tag, end_tag) in enumerate(
            [
                ("<!-- RBB:INVARIANTS:BEGIN -->", "<!-- RBB:INVARIANTS:END -->"),
                ("<!-- RBB:INVARIANTS -->", "<!-- /RBB:INVARIANTS -->"),
            ]
        ):
            sdir = tmp / f"inv-over-{idx}"
            sdir.mkdir()
            inv_lines = [f"{n}. Mandatory invariant rule number {n}: " + ("guardrail " * 12) for n in range(1, 16)]
            inv_block = f"{begin_tag}\n" + "\n".join(inv_lines) + f"\n{end_tag}"
            (sdir / "SKILL.md").write_text(
                f"---\nname: inv-over-{idx}\ndescription: Guardrail skill\n---\n\n{inv_block}\n\n## Notes\n\nExtra text.\n",
                encoding="utf-8",
                newline="\n",
            )
            compiled = compile_generic_skill(sdir, hosts=["chatgpt"])
            entry = compiled["manifest"]["entries"][0]
            self.assertFalse(entry["budget"]["ok"])
            self.assertTrue(entry["guardrail_overflow"])
            out_text = compiled["files"]["chatgpt/chat_prompt.md"].decode("utf-8")
            self.assertIn(inv_block, out_text)

            with self.assertRaises(ValueError):
                compile_generic_skill(sdir, hosts=["chatgpt"], strict=True)

        # 2. Compact invariant block fits while non-invariant filler is trimmed cleanly
        fit_dir = tmp / "inv-fit"
        fit_dir.mkdir()
        inv_small = "<!-- RBB:INVARIANTS:BEGIN -->\n1. Never fabricate test output.\n<!-- RBB:INVARIANTS:END -->"
        filler = "\n".join(f"- Filler note {n}: " + ("extra " * 15) for n in range(1, 30))
        (fit_dir / "SKILL.md").write_text(
            f"---\nname: inv-fit\ndescription: Short desc\n---\n\n{inv_small}\n\n## Filler\n\n{filler}\n",
            encoding="utf-8",
            newline="\n",
        )
        compiled_fit = compile_generic_skill(fit_dir, hosts=["chatgpt"])
        entry_fit = compiled_fit["manifest"]["entries"][0]
        self.assertTrue(entry_fit["budget"]["ok"])
        self.assertFalse(entry_fit["guardrail_overflow"])
        self.assertIn(inv_small, compiled_fit["files"]["chatgpt/chat_prompt.md"].decode("utf-8"))

        # 3. Repo root SKILL.md overflows chatgpt's 1500-char limit explicitly instead of slicing invariants
        root_chat = compile_generic_skill(ROOT, hosts=["chatgpt"])["manifest"]["entries"][0]
        self.assertFalse(root_chat["budget"]["ok"])
        self.assertTrue(root_chat["guardrail_overflow"])


if __name__ == "__main__":
    unittest.main()
