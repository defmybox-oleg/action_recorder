"""Тесты оболочки: наличие Chromium и сборка окна."""

import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from action_recorder.gui.app import bundled_chromium_present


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
            self.assertEqual(root.title(), "Запись действий")
            self.assertEqual(shell.status.get(), "Нажми «Записать»")
            root.after(200, root.destroy)
            root.update()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass


if __name__ == "__main__":
    unittest.main()
