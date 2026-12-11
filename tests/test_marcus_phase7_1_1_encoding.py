import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import integrations


class TestMarcusPhase711Encoding(unittest.TestCase):
    def test_01_probe_cli_handles_utf8_box_drawing_emoji_and_invalid_bytes(self):
        # Emits valid UTF-8 (box-drawing, emoji) + CP1252-incompatible byte 0x90 + invalid UTF-8 0xFF
        child_code = (
            "import sys; "
            "sys.stdout.buffer.write('┌─ MARCUS 🚀 ─┐\\n'.encode('utf-8') + b'\\x90\\xff\\xfe'); "
            "sys.stderr.buffer.write('warn: │ '.encode('utf-8') + b'\\x90')"
        )
        ok, rc, out, err = integrations._probe_cli(sys.executable, ["-c", child_code], timeout=10)
        self.assertTrue(ok)
        self.assertEqual(rc, 0)
        self.assertIsNone(err)
        self.assertIn("MARCUS", out)
        self.assertIn("\ufffd", out)  # invalid bytes replaced safely, no UnicodeDecodeError

    def test_02_marcus_interactive_startup_clean_without_readerthread_error(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(HERMES_DIR, "marcus.py")],
            input="/status\n/agents list\n/exit\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("UnicodeDecodeError", proc.stderr)
        self.assertNotIn("_readerthread", proc.stderr)
        self.assertIn("MARCUS TERMINAL", proc.stdout)
        self.assertIn("research_agent", proc.stdout)

    def test_03_existing_ascii_cli_compatibility(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(HERMES_DIR, "marcus.py"), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("MARCUS v", proc.stdout)
        self.assertEqual(proc.stderr, "")


if __name__ == "__main__":
    unittest.main()
