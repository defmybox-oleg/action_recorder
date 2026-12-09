"""Тесты сохранения состояний: дедупликация, лимиты, ошибки."""

import gzip
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.config import Settings
from action_recorder.states import Capture, StateRecorder
from action_recorder.writer import SessionWriter


def snapshot(**overrides):
    data = {
        "url": "https://1c.example/registry",
        "title": "Реестр",
        "viewport": {"w": 1600, "h": 900, "dpr": 1, "zoom": 1},
        "scroll": {"x": 0, "y": 0},
        "elements": 120,
        "html": "<html><body><h1>Реестр</h1></body></html>",
        "text": "Реестр",
        "tables": [],
        "truncated": False,
    }
    data.update(overrides)
    return data


def fake_capture(payload, screenshot=b"jpeg-bytes"):
    def capture(_page):
        return Capture(snapshot=payload, screenshot=screenshot)

    return capture


class StateRecorderTest(unittest.TestCase):
    def _recorder(self, tmp, capture=None, settings=None):
        writer = SessionWriter(Path(tmp))
        writer.open()
        self.addCleanup(writer.close)
        return StateRecorder(settings or Settings(), writer, capture=capture)

    def test_writes_state_screenshot_and_payloads(self):
        with TemporaryDirectory() as tmp:
            recorder = self._recorder(tmp, fake_capture(snapshot()))
            state = recorder.capture(None)
            root = Path(tmp)
            self.assertEqual(state.id, 0)
            self.assertEqual(state.url, "https://1c.example/registry")
            self.assertEqual(state.screenshot, "screenshots/000.jpg")
            self.assertTrue((root / "screenshots/000.jpg").exists())
            self.assertTrue((root / "states/000.json").exists())
            meta = json.loads((root / "states/000.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["title"], "Реестр")
            self.assertTrue((root / state.dom["file"]).exists())
            self.assertTrue((root / state.text["file"]).exists())

    def test_dom_is_stored_once(self):
        with TemporaryDirectory() as tmp:
            recorder = self._recorder(tmp, fake_capture(snapshot()))
            first = recorder.capture(None)
            second = recorder.capture(None)
            self.assertEqual(first.dom["hash"], second.dom["hash"])
            self.assertEqual(len(list((Path(tmp) / "dom").iterdir())), 1)
            self.assertEqual(len(list((Path(tmp) / "screenshots").iterdir())), 2)

    def test_changed_dom_is_stored_separately(self):
        with TemporaryDirectory() as tmp:
            payloads = [snapshot(), snapshot(html="<html><body>Другое</body></html>")]
            recorder = self._recorder(tmp, lambda _page: Capture(snapshot=payloads.pop(0)))
            first = recorder.capture(None)
            second = recorder.capture(None)
            self.assertNotEqual(first.dom["hash"], second.dom["hash"])
            self.assertEqual(len(list((Path(tmp) / "dom").iterdir())), 2)

    def test_dom_is_gzipped(self):
        with TemporaryDirectory() as tmp:
            recorder = self._recorder(tmp, fake_capture(snapshot()))
            state = recorder.capture(None)
            with gzip.open(Path(tmp) / state.dom["file"], "rt", encoding="utf-8") as handle:
                self.assertIn("<h1>Реестр</h1>", handle.read())

    def test_tables_are_counted(self):
        tables = [
            {"label": "#grid", "headers": [{"text": "Форма", "sort": "ascending"}],
             "rows": [{"cells": ["0503164"], "selected": False}], "rowCount": 2, "truncated": True}
        ]
        with TemporaryDirectory() as tmp:
            recorder = self._recorder(tmp, fake_capture(snapshot(tables=tables)))
            state = recorder.capture(None)
            self.assertEqual(state.tables["count"], 1)
            self.assertEqual(state.tables["rows"], 2)
            stored = json.loads((Path(tmp) / state.tables["file"]).read_text(encoding="utf-8"))
            self.assertEqual(stored[0]["label"], "#grid")

    def test_budget_switches_to_econom(self):
        with TemporaryDirectory() as tmp:
            warnings = []
            settings = replace(Settings(), max_total_mb=0)
            recorder = StateRecorder(
                settings, SessionWriter(Path(tmp)), capture=fake_capture(snapshot()),
                warn=warnings.append,
            )
            recorder.capture(None)
            self.assertTrue(recorder.econom)
            self.assertTrue(warnings)
            second = recorder.capture(None)
            self.assertIsNone(second.dom)
            self.assertIn("экономный режим", second.error)

    def test_empty_payloads_are_skipped(self):
        with TemporaryDirectory() as tmp:
            recorder = self._recorder(tmp, fake_capture(snapshot(html="", text="")))
            state = recorder.capture(None)
            self.assertIsNone(state.dom)
            self.assertIsNone(state.text)
            self.assertFalse((Path(tmp) / "dom").exists())

    def test_capture_error_is_recorded(self):
        def broken(_page):
            raise RuntimeError("браузер закрылся")

        with TemporaryDirectory() as tmp:
            recorder = self._recorder(tmp, broken)
            state = recorder.capture(None)
            self.assertIn("браузер закрылся", state.error)
            self.assertIsNone(state.dom)

    def test_no_screenshot_is_not_an_error(self):
        with TemporaryDirectory() as tmp:
            recorder = self._recorder(tmp, fake_capture(snapshot(), screenshot=None))
            state = recorder.capture(None)
            self.assertIsNone(state.screenshot)
            self.assertIsNone(state.error)


if __name__ == "__main__":
    unittest.main()
