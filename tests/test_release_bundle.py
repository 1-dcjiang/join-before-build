from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import make_release_bundle as bundle  # noqa: E402


class TestReleaseBundlePolicy(unittest.TestCase):
    def test_version_comes_from_skill_frontmatter(self):
        self.assertRegex(bundle.read_version(), r"^[0-9]")

    def test_version_mismatch_is_refused_before_writing(self):
        tmp = tempfile.mkdtemp(prefix="rbb_rel_")
        self.addCleanup(shutil.rmtree, tmp, True)
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "make_release_bundle.py"),
                "--version",
                "0.0.0",
                "--out-dir",
                tmp,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("SKILL.md", proc.stderr)

    def test_tag_must_point_to_head(self):
        tmp = tempfile.mkdtemp(prefix="rbb_rel_")
        self.addCleanup(shutil.rmtree, tmp, True)
        with (
            mock.patch.object(bundle, "read_version", return_value="1.2.9"),
            mock.patch.object(
                bundle,
                "_git",
                return_value=subprocess.CompletedProcess([], 0, "", ""),
            ),
            mock.patch.object(bundle, "_git_required", side_effect=["tagsha", "headsha"]),
            self.assertRaisesRegex(ValueError, "不指向当前 HEAD"),
        ):
            bundle.build("1.2.9", Path(tmp))

    def test_existing_asset_is_not_overwritten(self):
        tmp = tempfile.mkdtemp(prefix="rbb_rel_")
        self.addCleanup(shutil.rmtree, tmp, True)
        Path(tmp, "SHA256SUMS").write_text("sentinel\n", encoding="utf-8")
        with (
            mock.patch.object(bundle, "ensure_release_policy", return_value="v1.2.9"),
            self.assertRaisesRegex(ValueError, "拒绝覆盖"),
        ):
            bundle.build("1.2.9", Path(tmp))
        self.assertEqual(Path(tmp, "SHA256SUMS").read_text(encoding="utf-8"), "sentinel\n")

    def test_dist_assets_pack_all_hosts_and_manifest_reproducibly(self):
        tmp1 = Path(tempfile.mkdtemp(prefix="rbb_dist1_"))
        tmp2 = Path(tempfile.mkdtemp(prefix="rbb_dist2_"))
        self.addCleanup(shutil.rmtree, tmp1, True)
        self.addCleanup(shutil.rmtree, tmp2, True)

        version = bundle.read_version()
        zip1, man1 = bundle.build_dist_assets(version, tmp1)
        zip2, man2 = bundle.build_dist_assets(version, tmp2)

        self.assertTrue(zip1.is_file())
        self.assertTrue(man1.is_file())
        self.assertEqual(zip1.read_bytes(), zip2.read_bytes())
        self.assertEqual(man1.read_bytes(), man2.read_bytes())

        manifest = json.loads(man1.read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], 1)
        self.assertGreaterEqual(len(manifest["entries"]), 50)

        with zipfile.ZipFile(zip1) as zf:
            names = set(zf.namelist())
            self.assertIn("dist/manifest.json", names)
            for entry in manifest["entries"]:
                self.assertIn(entry["path"], names)


class TestReleaseBundleSnapshot(unittest.TestCase):
    """只在 v<SKILL version> 指向当前 HEAD 时跑；普通 PR 没有这个 tag。"""

    def _assert_lean_skill_zip(self, zf: zipfile.ZipFile, version: str) -> None:
        prefix = f"reuse-before-build-{version}/"
        names = zf.namelist()
        self.assertTrue(names)
        self.assertTrue(all(n.startswith(prefix) for n in names))
        self.assertTrue(all(not n.endswith("/") for n in names))
        inners = {n[len(prefix):] for n in names}
        # Required runtime files
        for required in (
            "SKILL.md",
            "QUICK_PROMPT.md",
            "LICENSE",
            "README.md",
            "localization.contract.json",
            "prompt-digests.json",
            "references/host-adapters.md",
            "scripts/verify_localized.py",
        ):
            self.assertIn(required, inners)
        # Dev-only directories / files must never ship in the end-user skill bundle
        forbidden_top = {"evals", "tests", "server", "web", "workshop", "compiler", "scripts/ab_eval.py", "index.html", "CHANGELOG.md"}
        for inner in inners:
            top = inner.split("/", 1)[0]
            self.assertNotIn(top, forbidden_top, f"bloated entry in skill zip: {inner}")
        total_uncompressed = sum(i.file_size for i in zf.infolist())
        self.assertLess(total_uncompressed, 400 * 1024, f"skill zip too large: {total_uncompressed} bytes")
        skill = zf.read(prefix + "SKILL.md").decode("utf-8")
        self.assertIn(f"version: {version}", skill)

    def test_skill_package_is_lean_self_contained_and_matches_compiler(self):
        version = bundle.read_version()
        tmp = Path(tempfile.mkdtemp(prefix="rbb_skill_pkg_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        zip_path = tmp / f"reuse-before-build-v{version}.zip"
        bundle._write_skill_archive(version, zip_path)

        with zipfile.ZipFile(zip_path) as zf:
            self._assert_lean_skill_zip(zf, version)
            zf.extractall(tmp / "extracted")

        # Byte-for-byte parity with the compiled agent-skills skill/ output
        from compiler.canonical import load_canonical
        from compiler.compile import compile_host

        sources = load_canonical(ROOT)
        host = next(h for h in sources.registry["hosts"] if h.get("slug") == "agent-skills")
        compiled = compile_host(host, sources)
        files = bundle._skill_package_files(version)
        for rel, raw in compiled.files.items():
            inner = rel.split("skill/", 1)[1]
            self.assertEqual(files[inner], raw, f"drift from compiled skill_dir for {inner}")

        # Bundled verify_localized.py --canonical passes on extracted SKILL.md (self-contained runtime)
        root_dir = tmp / "extracted" / f"reuse-before-build-{version}"
        proc = subprocess.run(
            [sys.executable, str(root_dir / "scripts" / "verify_localized.py"), str(root_dir / "SKILL.md"), "--canonical"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

        # Bundled prompt_digest.py --verify passes inside the skill package
        proc2 = subprocess.run(
            [sys.executable, str(root_dir / "scripts" / "prompt_digest.py"), "--verify"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=60, cwd=str(root_dir),
        )
        self.assertEqual(proc2.returncode, 0, proc2.stdout + proc2.stderr)

    def test_zip_is_tag_snapshot_and_sums_match(self):
        if shutil.which("git") is None:
            self.skipTest("git not available; release snapshot test requires git (preinstalled on CI runners)")
        version = bundle.read_version()
        tag_ref = f"refs/tags/v{version}^{{commit}}"
        tag = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--verify", tag_ref],
            capture_output=True,
            text=True,
            check=False,
        )
        head = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if tag.returncode != 0 or tag.stdout.strip() != head.stdout.strip():
            self.skipTest(f"v{version} 不存在或不指向当前 HEAD；发布包测试只在打 tag 的提交上跑")

        tmp = Path(tempfile.mkdtemp(prefix="rbb_rel_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        archive, dist_archive, manifest, doc, sums = bundle.build(version, tmp)

        self.assertTrue(archive.is_file())
        self.assertTrue(dist_archive.is_file())
        self.assertTrue(manifest.is_file())
        self.assertTrue(doc.is_file())
        self.assertEqual(doc.read_bytes(), (ROOT / "references" / "integration-seam.md").read_bytes())

        with zipfile.ZipFile(archive) as zf:
            self._assert_lean_skill_zip(zf, version)

        lines = sums.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 4)
        for line in lines:
            digest, name = line.split("  ", 1)
            path = tmp / name
            self.assertEqual(
                digest,
                hashlib.sha256(path.read_bytes()).hexdigest(),
                f"{name} 的 SHA256SUMS 与实际文件不一致",
            )

    def test_main_refuses_existing_output(self):
        tmp = Path(tempfile.mkdtemp(prefix="rbb_rel_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "integration-seam.md").write_text("sentinel\n", encoding="utf-8")
        with mock.patch.object(bundle, "ensure_release_policy", return_value="v1.2.9"):
            rc = bundle.main(["--version", bundle.read_version(), "--out-dir", str(tmp)])
        self.assertEqual(rc, 2)
        self.assertEqual((tmp / "integration-seam.md").read_text(encoding="utf-8"), "sentinel\n")


if __name__ == "__main__":
    unittest.main()
