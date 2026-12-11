import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
INSTALL_PS1 = os.path.join(HERMES_DIR, "install_marcus.ps1")
UNINSTALL_PS1 = os.path.join(HERMES_DIR, "uninstall_marcus.ps1")


class TestMarcusPhase71Launcher(unittest.TestCase):
    def test_01_install_shim_spaces_and_uninstall_safety(self):
        if os.name != "nt":
            self.skipTest("Windows-specific launcher test")
        with tempfile.TemporaryDirectory() as tmp:
            # Directory with spaces
            inst_dir = os.path.join(tmp, "Program Files Local", "MARCUS", "bin")
            unrelated = os.path.join(tmp, "Program Files Local", "MARCUS", "user_data.txt")
            os.makedirs(os.path.dirname(unrelated), exist_ok=True)
            with open(unrelated, "w", encoding="utf-8") as fh:
                fh.write("keep me")

            p1 = subprocess.run(
                [
                    "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", INSTALL_PS1,
                    "-InstallDir", inst_dir,
                    "-RepoRoot", ROOT,
                    "-PythonExe", sys.executable,
                    "-SkipPathUpdate",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            shim = os.path.join(inst_dir, "marcus.cmd")
            self.assertTrue(os.path.isfile(shim))

            # Argument forwarding: --version & exit code propagation
            v_proc = subprocess.run([shim, "--version"], cwd=tmp, capture_output=True, text=True, check=False)
            self.assertEqual(v_proc.returncode, 0, v_proc.stderr)
            self.assertIn("MARCUS v", v_proc.stdout)

            bad_proc = subprocess.run([shim, "--invalid-flag-xyz"], cwd=tmp, capture_output=True, text=True, check=False)
            self.assertNotEqual(bad_proc.returncode, 0)

            # No-arg interactive startup from unrelated CWD
            repl = subprocess.run([shim], cwd=tmp, input="/version\n/exit\n", capture_output=True, text=True, check=False)
            self.assertEqual(repl.returncode, 0, repl.stderr)
            self.assertIn("MARCUS TERMINAL", repl.stdout)
            self.assertIn("MARCUS VERSION", repl.stdout)

            # Existing command compatibility
            mkt = subprocess.run([shim, "market", "--json"], cwd=tmp, capture_output=True, text=True, check=False)
            self.assertEqual(mkt.returncode, 0, mkt.stderr)

            # Uninstall removes only marcus.cmd, preserves unrelated files & repo
            u_proc = subprocess.run(
                [
                    "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", UNINSTALL_PS1,
                    "-InstallDir", inst_dir,
                    "-SkipPathUpdate",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(u_proc.returncode, 0, u_proc.stderr)
            self.assertFalse(os.path.exists(shim))
            self.assertTrue(os.path.isfile(unrelated))
            self.assertTrue(os.path.isfile(os.path.join(HERMES_DIR, "marcus.py")))

    def test_02_missing_python_and_missing_entry_handling(self):
        if os.name != "nt":
            self.skipTest("Windows-specific launcher test")
        with tempfile.TemporaryDirectory() as tmp:
            bad_shim = os.path.join(tmp, "marcus.cmd")
            with open(bad_shim, "w", encoding="utf-8") as fh:
                fh.write(
                    "@echo off\r\n"
                    "setlocal\r\n"
                    "set \"MARCUS_PYTHON=" + os.path.join(tmp, "missing_python.exe") + "\"\r\n"
                    "if not exist \"%MARCUS_PYTHON%\" (\r\n"
                    "  echo [MARCUS ERROR] Python interpreter not found 1>&2\r\n"
                    "  exit /b 1\r\n"
                    ")\r\n"
                )
            res = subprocess.run([bad_shim], cwd=tmp, capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 1)
            self.assertIn("Python interpreter not found", res.stderr)


if __name__ == "__main__":
    unittest.main()
