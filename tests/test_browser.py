"""Тесты описания браузера (без запуска)."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.browser import BrowserSpec


class BrowserSpecTest(unittest.TestCase):
    def test_bundled_is_valid(self):
        BrowserSpec(mode="bundled").validate()

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            BrowserSpec(mode="firefox").validate()

    def test_exe_requires_path(self):
        with self.assertRaises(ValueError):
            BrowserSpec(mode="exe").validate()

    def test_exe_missing_file(self):
        with self.assertRaises(ValueError):
            BrowserSpec(mode="exe", executable="C:/no/such/browser.exe").validate()

    def test_exe_existing_file(self):
        with TemporaryDirectory() as tmp:
            exe = Path(tmp) / "browser.exe"
            exe.write_bytes(b"MZ")
            BrowserSpec(mode="exe", executable=exe).validate()

    def test_describe(self):
        self.assertIn("bundled", BrowserSpec().describe())
        self.assertIn("9222", BrowserSpec(mode="cdp").describe())


if __name__ == "__main__":
    unittest.main()
