"""Тесты выбора вкладки для снимка состояния."""

import unittest
from types import SimpleNamespace

from action_recorder.browser import BrowserSpec
from action_recorder.config import Settings
from action_recorder.session import RecorderSession


class FakePage:
    def __init__(self, closed: bool = False) -> None:
        self._closed = closed

    def is_closed(self) -> bool:
        return self._closed


class CapturePageTest(unittest.TestCase):
    def make_session(self) -> RecorderSession:
        return RecorderSession(
            url="about:blank",
            settings=Settings(),
            spec=BrowserSpec(),
            verbose=False,
        )

    def test_prefers_page_of_last_action(self):
        session = self.make_session()
        main = FakePage()
        popup = FakePage()
        session._page = main
        session._listener = SimpleNamespace(last_page=popup)
        self.assertIs(session._capture_page(), popup)

    def test_falls_back_when_popup_closed(self):
        session = self.make_session()
        main = FakePage()
        session._page = main
        session._listener = SimpleNamespace(last_page=FakePage(closed=True))
        self.assertIs(session._capture_page(), main)

    def test_falls_back_without_listener(self):
        session = self.make_session()
        main = FakePage()
        session._page = main
        self.assertIs(session._capture_page(), main)

    def test_no_page_at_all(self):
        session = self.make_session()
        self.assertIsNone(session._capture_page())


if __name__ == "__main__":
    unittest.main()
