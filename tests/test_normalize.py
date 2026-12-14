"""Тесты нормализации событий в шаги."""

import unittest

from action_recorder.config import Settings
from action_recorder.normalize import build_steps


def event(seq, kind, t_ms=0.0, page="p1", url="https://1c.example/", **data):
    return {
        "seq": seq,
        "kind": kind,
        "ts": "2026-12-09T12:00:00",
        "t_ms": t_ms,
        "page": page,
        "frame": {"index": 0, "depth": 0, "path": []},
        "url": url,
        "title": "",
        "data": data,
    }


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
        "ancestors": [],
    }
    base.update(overrides)
    return base


def field(**overrides):
    base = button(
        tag="input",
        type="text",
        id="role",
        accName="Роль",
        text="",
        value="",
        role="textbox",
    )
    base.update(overrides)
    return base


class BuildStepsTest(unittest.TestCase):
    def build(self, events):
        return build_steps(events, Settings())

    def test_click_is_a_step(self):
        steps, _ = self.build([event(1, "click", target=button(), control=button())])
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].action, "click")
        self.assertEqual(steps[0].target["id"], "sign")

    def test_click_navigation_merges(self):
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, target=button(), control=button()),
                event(2, "navigate", t_ms=400),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertTrue(steps[0].caused_navigation)

    def test_standalone_navigation(self):
        steps, _ = self.build(
            [
                event(1, "page_open", t_ms=0, url="about:blank"),
                event(2, "navigate", t_ms=100, url="about:blank"),
                event(3, "navigate", t_ms=5000, url="https://1c.example/other"),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].action, "navigate")
        self.assertIn("https://1c.example", steps[0].input["url"])

    def test_input_is_merged(self):
        steps, _ = self.build(
            [
                event(1, "input", t_ms=0, target=field(value="Э", valueLength=1)),
                event(2, "input", t_ms=100, target=field(value="Эк", valueLength=2)),
                event(3, "input", t_ms=200, target=field(value="Эко", valueLength=3)),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].action, "fill")
        self.assertEqual(steps[0].input["text"], "Эко")

    def test_input_split_by_pause(self):
        steps, _ = self.build(
            [
                event(1, "input", t_ms=0, target=field(value="а")),
                event(2, "input", t_ms=5000, target=field(value="аб")),
            ]
        )
        self.assertEqual(len(steps), 2)

    def test_input_split_by_other_field(self):
        steps, _ = self.build(
            [
                event(1, "input", t_ms=0, target=field(id="a")),
                event(2, "input", t_ms=100, target=field(id="b")),
            ]
        )
        self.assertEqual(len(steps), 2)

    def test_select_replaces_click(self):
        select = button(tag="select", type=None, id="role", accName="Роль",
                        selectedText="Экономист", text="")
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, target=select, control=select),
                event(2, "change", t_ms=300, control=select),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].action, "select")
        self.assertEqual(steps[0].input["selected"], "Экономист")

    def test_checkbox(self):
        checkbox = button(tag="input", type="checkbox", id="agree", checked=True, text="")
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, target=checkbox, control=checkbox),
                event(2, "change", t_ms=200, control=checkbox),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].action, "check")
        self.assertTrue(steps[0].input["checked"])

    def test_dblclick_replaces_two_clicks(self):
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, clicks=1, target=button(), control=button()),
                event(2, "click", t_ms=100, clicks=2, target=button(), control=button()),
                event(3, "dblclick", t_ms=100, target=button(), control=button()),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].action, "dblclick")

    def test_two_clicks_apart_are_kept(self):
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, clicks=1, target=button(), control=button()),
                event(2, "click", t_ms=900, clicks=1, target=button(), control=button()),
            ]
        )
        self.assertEqual(len(steps), 2)

    def test_key_press(self):
        steps, _ = self.build(
            [
                event(
                    1,
                    "key",
                    key="Enter",
                    code="Enter",
                    editable=True,
                    ctrl=False,
                    alt=False,
                    shift=False,
                    meta=False,
                    control=field(),
                )
            ]
        )
        self.assertEqual(steps[0].action, "press")
        self.assertEqual(steps[0].input["key"], "Enter")
        self.assertTrue(steps[0].input["editable"])

    def test_scroll_is_aggregated_and_marked_noise(self):
        steps, _ = self.build(
            [
                event(1, "scroll", t_ms=0, target=None, doc=True, x=0, y=100),
                event(2, "scroll", t_ms=300, target=None, doc=True, x=0, y=400),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertTrue(steps[0].noise)
        self.assertEqual(steps[0].input["y"], 400)

    def test_submit_is_attached(self):
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, target=button(), control=button()),
                event(2, "submit", t_ms=200, control=None, valid=True),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertTrue(steps[0].submitted)

    def test_drop_clears_previous_steps(self):
        steps, info = self.build(
            [
                event(1, "click", t_ms=0, target=button(), control=button()),
                event(2, "mark", t_ms=100, mark="drop", note=""),
                event(3, "click", t_ms=200, target=button(id="find"), control=button(id="find")),
            ]
        )
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].target["id"], "find")
        self.assertEqual(info["started_from_seq"], 2)

    def test_human_mark_attaches_to_last_step(self):
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, target=button(), control=button()),
                event(2, "mark", t_ms=100, mark="human", note="сертификат"),
            ]
        )
        self.assertTrue(steps[0].human)
        self.assertEqual(steps[0].note, "сертификат")

    def test_note_mark(self):
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, target=button(), control=button()),
                event(2, "mark", t_ms=100, mark="note", note="форма 0503164"),
            ]
        )
        self.assertEqual(steps[0].note, "форма 0503164")

    def test_pause_becomes_manual_step(self):
        steps, _ = self.build(
            [
                event(1, "click", t_ms=0, target=button(), control=button()),
                event(2, "mark", t_ms=100, mark="pause_start", note=""),
                event(3, "mark", t_ms=3100, mark="pause_end", note=""),
            ]
        )
        self.assertEqual([step.action for step in steps], ["click", "manual_wait"])
        self.assertEqual(steps[1].input["duration_ms"], 3000)
        self.assertTrue(steps[1].human)

    def test_block_marks_are_reported(self):
        steps, info = self.build(
            [
                event(1, "mark", t_ms=0, mark="block_begin", note=""),
                event(2, "click", t_ms=100, target=button(), control=button()),
                event(3, "mark", t_ms=200, mark="block_end", note=""),
            ]
        )
        self.assertEqual(info["block"], (1, 3))
        self.assertEqual(len(steps), 1)

    def test_dialog_and_download(self):
        steps, _ = self.build(
            [
                event(1, "dialog", t_ms=0, type="confirm", message="Удалить?", action="accept"),
                event(2, "download", t_ms=100, name="report.txt", file="downloads/000_report.txt"),
            ]
        )
        self.assertEqual([step.action for step in steps], ["dialog", "download"])

    def test_about_blank_is_skipped(self):
        steps, _ = self.build(
            [
                event(1, "page_open", t_ms=0, url="about:blank"),
                event(2, "navigate", t_ms=100, url="about:blank"),
            ]
        )
        self.assertEqual(steps, [])

    def test_popup_attaches_to_previous_step(self):
        steps, _ = self.build(
            [
                event(1, "page_open", t_ms=0, url="about:blank"),
                event(2, "navigate", t_ms=100, url="about:blank"),
                event(3, "click", t_ms=200, target=button(), control=button()),
                event(4, "page_open", t_ms=700, page="p2", url="https://1c.example/sign"),
            ]
        )
        self.assertEqual([step.action for step in steps], ["click"])
        self.assertTrue(steps[0].opens_page)


if __name__ == "__main__":
    unittest.main()
