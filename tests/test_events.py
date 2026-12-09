"""Тесты модели событий."""

import unittest

from action_recorder.events import RawEvent, now_iso


class RawEventTest(unittest.TestCase):
    def test_to_dict_keeps_all_fields(self):
        event = RawEvent(
            seq=7,
            kind="click",
            ts="2026-12-09T12:00:00",
            t_ms=1234.56,
            page="p1",
            frame={"index": 0, "depth": 0, "path": []},
            url="https://1c.example/",
            title="Реестр",
            data={"x": 10},
        )
        payload = event.to_dict()
        self.assertEqual(payload["seq"], 7)
        self.assertEqual(payload["kind"], "click")
        self.assertEqual(payload["t_ms"], 1234.6)
        self.assertEqual(payload["frame"]["index"], 0)
        self.assertEqual(payload["data"], {"x": 10})

    def test_now_iso_without_microseconds(self):
        text = now_iso()
        self.assertNotIn(".", text)
        self.assertEqual(len(text), 19)

    def test_data_is_not_shared_between_events(self):
        first = RawEvent(1, "click", "t", 0.0, "p1", {}, "u", "t")
        second = RawEvent(2, "click", "t", 0.0, "p1", {}, "u", "t")
        first.data["x"] = 1
        self.assertEqual(second.data, {})


if __name__ == "__main__":
    unittest.main()
