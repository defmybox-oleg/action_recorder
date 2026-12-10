"""Тесты оболочки: выбор браузера и запуск окна."""

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from action_recorder.gui.app import browser_spec, bundled_chromium_present


class BrowserSpecTest(unittest.TestCase):
    def test_bundled_ignores_target(self):
        spec = browser_spec("bundled", "что угодно")
        self.assertEqual(spec.mode, "bundled")
        self.assertIsNone(spec.executable)

    def test_exe_requires_path(self):
        with self.assertRaises(ValueError):
            browser_spec("exe", "")

    def test_exe_missing_file(self):
        with self.assertRaises(ValueError):
            browser_spec("exe", "C:/no/such/browser.exe")

    def test_exe_existing_file(self):
        with TemporaryDirectory() as tmp:
            exe = Path(tmp) / "chromium-gost.exe"
            exe.write_bytes(b"MZ")
            spec = browser_spec("exe", str(exe))
            self.assertEqual(spec.mode, "exe")
            self.assertEqual(Path(spec.executable).name, "chromium-gost.exe")

    def test_cdp_default_and_custom(self):
        self.assertEqual(browser_spec("cdp", "").cdp_url, "http://127.0.0.1:9222")
        self.assertEqual(browser_spec("cdp", "http://localhost:9333").cdp_url,
                         "http://localhost:9333")

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            browser_spec("firefox", "")


class BundledChromiumTest(unittest.TestCase):
    def test_absent(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
            self.assertFalse(bundled_chromium_present())

    def test_present(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "ms-playwright" / "chromium-1255").mkdir(parents=True)
            with patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                self.assertTrue(bundled_chromium_present())


@unittest.skipUnless(
    sys.platform == "win32" and os.environ.get("AR_GUI_TESTS") == "1",
    "окно проверяется только по AR_GUI_TESTS=1",
)
class WindowSmokeTest(unittest.TestCase):
    def test_window_is_built_and_closed(self):
        import tkinter as tk

        from action_recorder.config import Settings
        from action_recorder.gui.app import Shell

        root = tk.Tk()
        try:
            shell = Shell(root, Settings())
            root.update()
            self.assertIn("action_recorder", root.title())
            self.assertEqual(shell.status.get(), "Готово")
            root.after(200, root.destroy)
            root.update()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass


if __name__ == "__main__":
    unittest.main()
