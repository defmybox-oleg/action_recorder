"""Тесты описания браузера (без запуска)."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.browser import BrowserSpec, find_chromium_gost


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


class FindChromiumGostTest(unittest.TestCase):
    def test_exe_with_name(self):
        with TemporaryDirectory() as tmp:
            exe = Path(tmp) / "chromium-gost.exe"
            exe.write_bytes(b"MZ")
            self.assertEqual(find_chromium_gost(roots=[Path(tmp)], saved=False), exe)

    def test_chrome_inside_gost_folder(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Chromium Gost"
            folder.mkdir()
            exe = folder / "chrome.exe"
            exe.write_bytes(b"MZ")
            self.assertEqual(find_chromium_gost(roots=[Path(tmp)], saved=False), exe)

    def test_nothing_found(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "readme.txt").write_text("нет браузера", encoding="utf-8")
            self.assertIsNone(find_chromium_gost(roots=[Path(tmp)], saved=False))


if __name__ == "__main__":
    unittest.main()
