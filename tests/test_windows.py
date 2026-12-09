"""Тесты окон Windows и записи кликов по координатам."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.capture.desktop import grab_screen, pillow_available
from action_recorder.capture.native import NativeInputRecorder
from action_recorder.capture.windows import (
    WindowsProbe,
    cursor_position,
    list_top_windows,
    screen_size,
)


@unittest.skipUnless(sys.platform == "win32", "windows-only")
class WindowProbeTest(unittest.TestCase):
    def test_top_windows_are_listed(self):
        self.assertTrue(list_top_windows())

    def test_cursor_position_is_numeric(self):
        point = cursor_position()
        self.assertIsInstance(point["x"], int)
        self.assertIsInstance(point["y"], int)

    def test_screen_size_is_positive(self):
        size = screen_size()
        self.assertGreater(size["w"], 0)
        self.assertGreater(size["h"], 0)

    def test_snapshot_has_expected_fields(self):
        windows = WindowsProbe().snapshot()
        self.assertIsInstance(windows, list)
        for window in windows:
            for key in ("hwnd", "title", "class", "pid", "exe", "rect"):
                self.assertIn(key, window)

    def test_filter_by_unknown_exe_gives_empty_list(self):
        self.assertEqual(WindowsProbe("no-such-browser.exe").snapshot(), [])


@unittest.skipUnless(sys.platform == "win32", "windows-only")
class NativeInputTest(unittest.TestCase):
    def test_thread_starts_and_stops(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "native.jsonl"
            recorder = NativeInputRecorder(path, WindowsProbe())
            recorder.start()
            recorder.stop()
            self.assertTrue(path.exists())
            self.assertEqual(recorder.count, 0)


@unittest.skipUnless(sys.platform == "win32", "windows-only")
class DesktopShotTest(unittest.TestCase):
    def test_pillow_is_available(self):
        self.assertTrue(pillow_available(), "для --desktop-shots нужен Pillow")

    def test_screen_is_grabbed(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "screen.png"
            self.assertTrue(grab_screen(path))
            self.assertGreater(path.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
