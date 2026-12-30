from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START_PY = ROOT / "start.py"
START_CMD = ROOT / "start.cmd"
START_SH = ROOT / "start.sh"


class TestStartLauncher(unittest.TestCase):
    def _run_start(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(START_PY), *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )

    def test_help_exits_zero_and_lists_expected_flags(self):
        proc = self._run_start("--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for flag in ("--port", "--no-browser", "--print-mcp", "--host", "--page", "--allow-lan"):
            self.assertIn(flag, proc.stdout)

    def test_print_mcp_exits_zero_and_outputs_all_client_configs(self):
        proc = self._run_start("--print-mcp")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        for label in ("Claude Code", "Cursor", "Codex", "DSH"):
            self.assertIn(label, out)
        self.assertIn("mcp.server", out)
        self.assertIn(str(ROOT.resolve()), out)

    def test_non_loopback_host_fails_closed_without_allow_lan(self):
        proc = self._run_start("--host", "0.0.0.0", "--no-browser")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--allow-lan", proc.stderr)

    def test_os_launchers_exist_and_reference_start_py(self):
        self.assertTrue(START_CMD.is_file(), "missing start.cmd")
        self.assertTrue(START_SH.is_file(), "missing start.sh")
        cmd_text = START_CMD.read_text(encoding="utf-8")
        sh_bytes = START_SH.read_bytes()
        sh_text = sh_bytes.decode("utf-8")

        self.assertIn("start.py", cmd_text)
        self.assertIn("start.py", sh_text)
        self.assertNotIn(b"\r\n", sh_bytes, "start.sh must use LF line endings")

    def test_start_py_has_no_dunder_version(self):
        source = START_PY.read_text(encoding="utf-8")
        self.assertNotIn("__version__", source)


if __name__ == "__main__":
    unittest.main()
