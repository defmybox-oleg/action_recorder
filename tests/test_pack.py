"""Тесты упаковки сессии в ZIP."""

import json
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.config import Settings
from action_recorder.pack import pack_session


def make_session(root: Path) -> Path:
    session = root / "session"
    session.mkdir(parents=True)
    (session / "session.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "name": "Подписание 0503164",
                "comment": "роль Экономист",
                "params": {"фамилия": "Иванов"},
                "start_url": "https://1c.example/",
                "started_at": "2026-12-09T12:00:00",
                "duration_sec": 42.0,
                "browser": {"mode": "bundled", "headless": False, "version": "159"},
                "environment": {"os": "Windows", "python": "3.14"},
                "counts": {"click": 3},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (session / "actions.jsonl").write_text(
        '{"seq":1,"kind":"click"}\n', encoding="utf-8"
    )
    (session / "native.jsonl").write_text("", encoding="utf-8")
    (session / "screenshots").mkdir()
    (session / "screenshots" / "000.jpg").write_bytes(b"\xff\xd8fakejpeg")
    return session


class PackSessionTest(unittest.TestCase):
    def test_zip_contains_core_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = make_session(root)
            result = pack_session(session, out_dir=root / "out", settings=Settings(root=root))
            self.assertTrue(result.path.exists())
            self.assertTrue(result.path.name.startswith("scenario_"))
            with zipfile.ZipFile(result.path) as archive:
                names = set(archive.namelist())
            for expected in ("scenario.json", "steps.md", "run.json", "README.txt",
                             "actions.jsonl", "screenshots/000.jpg"):
                self.assertIn(expected, names)

    def test_empty_files_are_skipped(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = make_session(root)
            result = pack_session(session, out_dir=root / "out", settings=Settings(root=root))
            self.assertIn("native.jsonl", result.skipped)
            with zipfile.ZipFile(result.path) as archive:
                self.assertNotIn("native.jsonl", archive.namelist())

    def test_run_json_has_no_home_path(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = make_session(root)
            result = pack_session(session, out_dir=root / "out", settings=Settings(root=root))
            with zipfile.ZipFile(result.path) as archive:
                run = json.loads(archive.read("run.json").decode("utf-8"))
            text = json.dumps(run, ensure_ascii=False)
            self.assertNotIn(str(Path.home()), text)
            self.assertEqual(run["generator"]["name"], "action_recorder")
            self.assertEqual(run["scenario"]["params"], {"фамилия": "Иванов"})
            self.assertIn("limits", run)
            self.assertEqual(run["files"]["count"], result.files)

    def test_readme_warns_about_secrets(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = make_session(root)
            result = pack_session(session, out_dir=root / "out", settings=Settings(root=root))
            with zipfile.ZipFile(result.path) as archive:
                readme = archive.read("README.txt").decode("utf-8")
            self.assertIn("Пароли", readme)
            self.assertIn("Подписание 0503164", readme)

    def test_repeated_pack_does_not_overwrite(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = make_session(root)
            settings = Settings(root=root)
            first = pack_session(session, out_dir=root / "out", settings=settings)
            second = pack_session(session, out_dir=root / "out", settings=settings)
            self.assertNotEqual(first.path, second.path)
            self.assertTrue(first.path.exists())
            self.assertTrue(second.path.exists())

    def test_size_limit_warning(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = make_session(root)
            settings = replace(Settings(root=root), max_total_mb=0)
            result = pack_session(session, out_dir=root / "out", settings=settings)
            self.assertIsNotNone(result.warning)

    def test_missing_session_dir(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                pack_session(Path(tmp) / "nope", out_dir=Path(tmp))

    def test_pack_builds_scenario_if_missing(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = make_session(root)
            self.assertFalse((session / "scenario.json").exists())
            pack_session(session, out_dir=root / "out", settings=Settings(root=root))
            self.assertTrue((session / "scenario.json").exists())
            self.assertTrue((session / "steps.md").exists())


if __name__ == "__main__":
    unittest.main()
