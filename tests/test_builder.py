"""Тесты сборки scenario.json по каталогу сессии."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.builder import build_session


def write_jsonl(path, items):
    path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in items) + "\n",
        encoding="utf-8",
    )


def button(**overrides):
    base = {
        "tag": "button",
        "type": "button",
        "id": "sign",
        "name": None,
        "classes": [],
        "role": "button",
        "accName": "Подписать",
        "text": "Подписать",
        "attrs": {},
        "bbox": [0, 0, 10, 10],
        "index": 0,
        "visible": True,
        "enabled": True,
        "checked": None,
        "secret": False,
        "value": None,
        "valueLength": 0,
        "selectedText": None,
        "counts": {"css": {"#sign": 1}, "text": {"Подписать": 1}},
        "ancestors": [],
    }
    base.update(overrides)
    return base


def event(seq, kind, t_ms=0.0, **data):
    return {
        "seq": seq,
        "kind": kind,
        "ts": "2026-12-09T12:00:01",
        "t_ms": t_ms,
        "page": "p1",
        "frame": {"index": 0, "depth": 0, "path": []},
        "url": "https://1c.example/registry",
        "title": "Реестр",
        "data": data,
    }


def state(state_id, *, url, t_ms, dom_hash, text_file, rows, text_chars=20):
    return {
        "id": state_id,
        "ts": "2026-12-09T12:00:01",
        "reason": "initial" if state_id == 0 else "after",
        "url": url,
        "title": "Реестр",
        "t_ms": t_ms,
        "screenshot": f"screenshots/{state_id:03d}.jpg",
        "dom": {"hash": dom_hash, "file": f"dom/{dom_hash}.html.gz", "chars": 100},
        "text": {"hash": text_file, "file": f"text/{text_file}.txt", "chars": text_chars},
        "tables": {"hash": f"t{state_id}", "file": f"tables/t{state_id}.json",
                   "count": 1, "rows": rows},
        "viewport": {"w": 1600, "h": 900, "dpr": 1},
        "scroll": {"x": 0, "y": 0},
        "elements": 10,
        "settled": True,
        "race": False,
        "ms": 50.0,
        "error": None,
    }


class BuildSessionTest(unittest.TestCase):
    def make_session(self, root: Path) -> Path:
        session = root / "session"
        (session / "text").mkdir(parents=True)
        (session / "states").mkdir()

        (session / "session.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "name": "Подписание 0503164",
                    "comment": "роль Экономист",
                    "params": {"фамилия": "Иванов"},
                    "started_at": "2026-12-09T12:00:00",
                    "start_url": "https://1c.example/registry",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        write_jsonl(
            session / "actions.jsonl",
            [
                event(1, "page_open", 0, url="about:blank"),
                event(2, "navigate", 100),
                event(3, "click", 1200, target=button(), control=button()),
                event(4, "mark", 1300, mark="human", note="выбор сертификата"),
            ],
        )
        write_jsonl(
            session / "timeline.jsonl",
            [
                {"state": 0, "seq_from": 0, "seq_to": 0, "reason": "initial"},
                {"state": 1, "seq_from": 2, "seq_to": 4, "settled": True},
            ],
        )
        (session / "text" / "t0.txt").write_text("Реестр\nФорма 0503164\n", encoding="utf-8")
        (session / "text" / "t1.txt").write_text(
            "Реестр\nФорма 0503164\nПодписано\n", encoding="utf-8"
        )
        for meta in (
            state(0, url="https://1c.example/registry", t_ms=100, dom_hash="aaa",
                  text_file="t0", rows=2),
            state(1, url="https://1c.example/registry", t_ms=1600, dom_hash="bbb",
                  text_file="t1", rows=2),
        ):
            (session / "states" / f"{meta['id']:03d}.json").write_text(
                json.dumps(meta, ensure_ascii=False), encoding="utf-8"
            )
        write_jsonl(
            session / "windows.jsonl",
            [
                {"state": 0, "windows": [], "pages": []},
                {
                    "state": 1,
                    "windows": [
                        {
                            "hwnd": 11,
                            "title": "Выбор сертификата",
                            "class": "#32770",
                            "pid": 100,
                            "exe": "chrome.exe",
                            "rect": {"x": 0, "y": 0, "w": 300, "h": 200},
                        }
                    ],
                    "pages": [],
                },
            ],
        )
        return session

    def test_scenario_structure(self):
        with TemporaryDirectory() as tmp:
            session = self.make_session(Path(tmp))
            scenario = build_session(session)
            self.assertEqual(scenario["name"], "Подписание 0503164")
            self.assertEqual(scenario["params"], {"фамилия": "Иванов"})
            self.assertEqual(len(scenario["steps"]), 1)
            self.assertTrue((session / "scenario.json").exists())
            self.assertTrue((session / "steps.md").exists())

    def test_target_has_selectors(self):
        with TemporaryDirectory() as tmp:
            session = self.make_session(Path(tmp))
            scenario = build_session(session)
            step = scenario["steps"][0]
            self.assertEqual(step["action"], "click")
            self.assertEqual(step["target"]["selector"], "#sign")
            self.assertTrue(step["target"]["selectors"][0]["unique"])
            self.assertNotIn("ancestors", step["target"])
            self.assertNotIn("counts", step["target"])

    def test_states_are_attached(self):
        with TemporaryDirectory() as tmp:
            session = self.make_session(Path(tmp))
            scenario = build_session(session)
            step = scenario["steps"][0]
            self.assertEqual(step["before"]["state"], 0)
            self.assertEqual(step["after"]["state"], 1)
            self.assertEqual(step["before"]["screenshot"], "screenshots/000.jpg")

    def test_wait_and_hints(self):
        with TemporaryDirectory() as tmp:
            session = self.make_session(Path(tmp))
            scenario = build_session(session)
            step = scenario["steps"][0]
            self.assertEqual(step["wait_for"]["kind"], "text")
            self.assertIn("Подписано", step["wait_for"]["value"])
            self.assertTrue(any("системное окно" in hint for hint in step["hints"]))

    def test_native_window_marks_human(self):
        with TemporaryDirectory() as tmp:
            session = self.make_session(Path(tmp))
            scenario = build_session(session)
            step = scenario["steps"][0]
            self.assertTrue(step["human"])
            self.assertIn("сертификат", step["note"])

    def test_timings_are_measured(self):
        with TemporaryDirectory() as tmp:
            session = self.make_session(Path(tmp))
            scenario = build_session(session)
            step = scenario["steps"][0]
            self.assertEqual(step["timings"]["action_to_state_ms"], 400.0)

    def test_steps_md_is_human_readable(self):
        with TemporaryDirectory() as tmp:
            session = self.make_session(Path(tmp))
            build_session(session)
            text = (session / "steps.md").read_text(encoding="utf-8")
            self.assertIn("Нажать «Подписать»", text)
            self.assertIn("здесь действует человек", text)

    def test_empty_session_does_not_crash(self):
        with TemporaryDirectory() as tmp:
            session = Path(tmp) / "empty"
            session.mkdir()
            scenario = build_session(session)
            self.assertEqual(scenario["steps"], [])


if __name__ == "__main__":
    unittest.main()
