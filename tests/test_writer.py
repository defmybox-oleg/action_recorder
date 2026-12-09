"""Тесты записи артефактов на диск."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.config import Settings
from action_recorder.writer import SessionWriter, make_session_dir, slugify


class SlugifyTest(unittest.TestCase):
    def test_latin(self):
        self.assertEqual(slugify("Sign 0503164"), "Sign-0503164")

    def test_cyrillic_falls_back(self):
        self.assertEqual(slugify("Подписание"), "session")

    def test_empty(self):
        self.assertEqual(slugify(None), "session")
        self.assertEqual(slugify("   "), "session")

    def test_long_is_cut(self):
        self.assertLessEqual(len(slugify("a" * 200)), 60)


class SessionDirTest(unittest.TestCase):
    def test_dirs_are_unique(self):
        with TemporaryDirectory() as tmp:
            settings = replace(Settings(), root=Path(tmp))
            first = make_session_dir(settings, "Sign")
            second = make_session_dir(settings, "Sign")
            self.assertNotEqual(first.path, second.path)
            self.assertTrue(first.path.is_dir())
            self.assertTrue(second.path.is_dir())
            self.assertEqual(first.path.parent, settings.sessions_dir)


class SessionWriterTest(unittest.TestCase):
    def test_jsonl_lines(self):
        with TemporaryDirectory() as tmp:
            with SessionWriter(Path(tmp)) as writer:
                writer.write({"seq": 1, "kind": "click"})
                writer.write({"seq": 2, "kind": "input"})
            lines = (Path(tmp) / "actions.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[0])["kind"], "click")
            self.assertEqual(json.loads(lines[1])["seq"], 2)

    def test_cyrillic_is_not_escaped(self):
        with TemporaryDirectory() as tmp:
            with SessionWriter(Path(tmp)) as writer:
                writer.write({"text": "Экономист"})
            raw = (Path(tmp) / "actions.jsonl").read_text(encoding="utf-8")
            self.assertIn("Экономист", raw)
            self.assertNotIn("\\u", raw)

    def test_separate_streams(self):
        with TemporaryDirectory() as tmp:
            with SessionWriter(Path(tmp)) as writer:
                writer.write({"seq": 1}, stream="actions.jsonl")
                writer.write({"seq": 1}, stream="network.jsonl")
            self.assertTrue((Path(tmp) / "actions.jsonl").exists())
            self.assertTrue((Path(tmp) / "network.jsonl").exists())

    def test_write_json_overwrites(self):
        with TemporaryDirectory() as tmp:
            with SessionWriter(Path(tmp)) as writer:
                writer.write_json("session.json", {"state": "recording"})
                writer.write_json("session.json", {"state": "finished"})
            payload = json.loads((Path(tmp) / "session.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["state"], "finished")


if __name__ == "__main__":
    unittest.main()
