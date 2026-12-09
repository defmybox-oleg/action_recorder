"""Интеграционный тест записи на живом браузере.

По умолчанию пропускается, чтобы обычный прогон был быстрым:

    AR_BROWSER_TESTS=1 .venv\\Scripts\\python.exe -m unittest tests.test_live -v
"""

import gzip
import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.browser import BrowserSession, BrowserSpec
from action_recorder.capture.console import ConsoleRecorder
from action_recorder.capture.listener import EventListener
from action_recorder.capture.network import NetworkRecorder
from action_recorder.capture.page_observer import PageObserver
from action_recorder.config import Settings
from action_recorder.selectors import build_selectors, describe_target
from action_recorder.states import StateRecorder
from action_recorder.writer import SessionWriter

PAGES = Path(__file__).parent / "fixtures" / "pages"
FORM_PAGE = PAGES / "form.html"


@unittest.skipUnless(
    os.environ.get("AR_BROWSER_TESTS") == "1",
    "нужен браузер: установи AR_BROWSER_TESTS=1",
)
class LiveCaptureTest(unittest.TestCase):
    def _record(self, tmp: str) -> list[dict]:
        settings = replace(Settings(), root=Path(tmp))
        session_dir = Path(tmp) / "session"
        writer = SessionWriter(session_dir)
        writer.open()
        spec = BrowserSpec(headless=True)
        with BrowserSession(spec, settings.downloads_dir) as browser:
            listener = EventListener(browser.context, writer)
            listener.install()
            page = browser.open(FORM_PAGE.as_uri())
            listener.attach(page)
            page.wait_for_timeout(150)
            page.check("#agree")
            page.select_option("#role", label="Экономист")
            page.fill("#form", "0503164")
            page.fill("#password", "s3cret-value")
            page.press("#form", "Enter")
            page.frame_locator("#inner").locator("#inner-btn").click()
            page.click("#sign")
            page.wait_for_timeout(300)
            listener.mark("human")
        writer.close()
        raw = (session_dir / "actions.jsonl").read_text(encoding="utf-8")
        return [json.loads(line) for line in raw.splitlines()]

    def test_events_are_recorded(self):
        with TemporaryDirectory() as tmp:
            events = self._record(tmp)
            kinds = [event["kind"] for event in events]
            for expected in ("navigate", "click", "change", "input", "key", "mark"):
                self.assertIn(expected, kinds, f"нет события {expected}: {kinds}")

    def test_sequence_is_monotonic(self):
        with TemporaryDirectory() as tmp:
            events = self._record(tmp)
            seqs = [event["seq"] for event in events]
            self.assertEqual(seqs, sorted(seqs))
            self.assertEqual(seqs, list(range(1, len(seqs) + 1)))

    def test_secrets_are_masked(self):
        with TemporaryDirectory() as tmp:
            events = self._record(tmp)
            raw = json.dumps(events, ensure_ascii=False)
            self.assertNotIn("s3cret-value", raw)
            masked = [
                event
                for event in events
                if event["kind"] == "input"
                and (event["data"].get("target") or {}).get("secret")
            ]
            self.assertTrue(masked, "нет ни одного замаскированного поля")
            self.assertIsNone(masked[0]["data"]["target"]["value"])
            self.assertEqual(masked[0]["data"]["target"]["valueLength"], 12)

    def test_checkbox_state_and_select_text(self):
        with TemporaryDirectory() as tmp:
            events = self._record(tmp)
            changes = [event for event in events if event["kind"] == "change"]
            self.assertTrue(changes)
            controls = [event["data"].get("control") or {} for event in changes]
            self.assertTrue(any(control.get("checked") is True for control in controls))
            self.assertTrue(
                any(control.get("selectedText") == "Экономист" for control in controls)
            )

    def test_frame_is_described(self):
        with TemporaryDirectory() as tmp:
            events = self._record(tmp)
            nested = [
                event
                for event in events
                if event["kind"] == "click" and event["frame"].get("depth") == 1
            ]
            self.assertTrue(nested, "клик во фрейме не записан")
            self.assertEqual(nested[0]["frame"]["path"][0]["index"], 0)

    def test_descriptor_has_something_to_build_selectors_from(self):
        with TemporaryDirectory() as tmp:
            events = self._record(tmp)
            click = next(
                event
                for event in events
                if event["kind"] == "click" and event["data"].get("target", {}).get("id") == "sign"
            )
            target = click["data"]["target"]
            self.assertEqual(target["tag"], "button")
            self.assertEqual(target["accName"], "Подписать")
            self.assertTrue(target["visible"])
            self.assertTrue(target["enabled"])
            self.assertTrue(target["ancestors"])
            self.assertEqual(click["frame"]["depth"], 0)

    def test_selectors_use_live_uniqueness(self):
        with TemporaryDirectory() as tmp:
            events = self._record(tmp)
            click = next(
                event
                for event in events
                if event["kind"] == "click" and event["data"].get("target", {}).get("id") == "sign"
            )
            target = click["data"]["target"]
            self.assertIn("counts", target)
            candidates = build_selectors(target)
            described = describe_target(candidates)
            self.assertEqual(described["selector"], "#sign")
            self.assertTrue(candidates[0].unique)
            text_candidates = [item for item in candidates if item.kind == "text"]
            self.assertTrue(text_candidates, "текстовый кандидат не построен")
            self.assertFalse(text_candidates[0].unique, "текст «Подписать» есть у двух кнопок")


@unittest.skipUnless(
    os.environ.get("AR_BROWSER_TESTS") == "1",
    "нужен браузер: установи AR_BROWSER_TESTS=1",
)
class LiveStateTest(unittest.TestCase):
    def _capture(self, tmp: str, prepare=None):
        settings = replace(Settings(), root=Path(tmp))
        writer = SessionWriter(Path(tmp))
        writer.open()
        with BrowserSession(BrowserSpec(headless=True), settings.downloads_dir) as browser:
            listener = EventListener(browser.context, writer)
            listener.install()
            page = browser.open(FORM_PAGE.as_uri())
            listener.attach(page)
            page.wait_for_timeout(150)
            if prepare is not None:
                prepare(page)
            recorder = StateRecorder(settings, writer)
            state = recorder.capture(page)
            second = recorder.capture(page)
            settled = page.evaluate(
                "(opt) => window.__arSettle(opt)", {"quiet": 100, "timeout": 1000}
            )
        writer.close()
        return state, second, settled

    def test_snapshot_has_text_tables_and_dom(self):
        with TemporaryDirectory() as tmp:
            state, _, settled = self._capture(tmp)
            root = Path(tmp)
            self.assertTrue(state.screenshot)
            self.assertTrue((root / state.screenshot).exists())
            self.assertTrue(settled["settled"])
            text = (root / state.text["file"]).read_text(encoding="utf-8")
            self.assertIn("Реестр форм", text)
            tables = json.loads((root / state.tables["file"]).read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(tables), 1)
            headers = [header["text"] for header in tables[0]["headers"]]
            self.assertEqual(headers[:3], ["Форма", "Дата", "Действие"])
            self.assertEqual(tables[0]["rowCount"], 2)
            self.assertEqual(tables[0]["rows"][0]["cells"][0], "0503164")
            with gzip.open(root / state.dom["file"], "rt", encoding="utf-8") as handle:
                dom = handle.read()
            self.assertIn('id="grid"', dom)
            self.assertNotIn("<script", dom)

    def test_identical_state_is_stored_once(self):
        with TemporaryDirectory() as tmp:
            first, second, _ = self._capture(tmp)
            self.assertEqual(first.dom["hash"], second.dom["hash"])
            self.assertEqual(first.text["hash"], second.text["hash"])
            self.assertEqual(len(list((Path(tmp) / "dom").iterdir())), 1)
            self.assertEqual(len(list((Path(tmp) / "text").iterdir())), 1)

    def test_password_value_is_not_in_dom(self):
        with TemporaryDirectory() as tmp:
            state, _, _ = self._capture(
                tmp, lambda page: page.fill("#password", "top-secret")
            )
            with gzip.open(Path(tmp) / state.dom["file"], "rt", encoding="utf-8") as handle:
                dom = handle.read()
            self.assertNotIn("top-secret", dom)


@unittest.skipUnless(
    os.environ.get("AR_BROWSER_TESTS") == "1",
    "нужен браузер: установи AR_BROWSER_TESTS=1",
)
class LiveExtrasTest(unittest.TestCase):
    def test_network_console_dialog_download(self):
        with TemporaryDirectory() as tmp:
            settings = replace(Settings(), root=Path(tmp))
            writer = SessionWriter(Path(tmp))
            writer.open()
            with BrowserSession(BrowserSpec(headless=True), settings.downloads_dir) as browser:
                listener = EventListener(browser.context, writer)
                listener.install()
                network = NetworkRecorder(browser.context, writer)
                network.install()
                console = ConsoleRecorder(browser.context, writer, listener)
                console.install()
                observer = PageObserver(browser.context, writer, listener, settings)
                observer.install()
                page = browser.open(FORM_PAGE.as_uri())
                listener.attach(page)
                page.wait_for_timeout(300)
                page.evaluate("() => console.log('password=secret123')")
                page.evaluate(
                    "() => { const a = document.createElement('a');"
                    " a.href = 'data:text/plain,hello'; a.download = 'report.txt';"
                    " document.body.appendChild(a); a.click(); }"
                )
                page.evaluate("() => setTimeout(() => confirm('Удалить форму?'), 50)")
                page.wait_for_timeout(600)
            writer.close()

            root = Path(tmp)
            network_lines = _read_jsonl(root / "network.jsonl")
            self.assertTrue(network_lines)
            page_requests = [
                line for line in network_lines if str(line.get("url", "")).endswith("form.html")
            ]
            self.assertTrue(page_requests, "запрос страницы не записан")
            self.assertEqual(page_requests[0]["status"], 200)
            self.assertNotIn("headers", page_requests[0])
            self.assertNotIn("body", page_requests[0])

            console_lines = _read_jsonl(root / "console.jsonl")
            texts = [line["text"] for line in console_lines]
            self.assertTrue(any("password=***" in text for text in texts), texts)
            self.assertFalse(any("secret123" in text for text in texts), texts)

            actions = _read_jsonl(root / "actions.jsonl")
            kinds = [line["kind"] for line in actions]
            self.assertIn("dialog", kinds)
            self.assertIn("download", kinds)
            dialog = next(line for line in actions if line["kind"] == "dialog")
            self.assertEqual(dialog["data"]["type"], "confirm")
            download = next(line for line in actions if line["kind"] == "download")
            self.assertEqual(download["data"]["name"], "report.txt")
            self.assertTrue(
                (root / download["data"]["file"]).exists(),
                f"файл не сохранён: {download['data']}",
            )

    def test_popup_is_recorded_as_new_page(self):
        with TemporaryDirectory() as tmp:
            settings = replace(Settings(), root=Path(tmp))
            writer = SessionWriter(Path(tmp))
            writer.open()
            with BrowserSession(BrowserSpec(headless=True), settings.downloads_dir) as browser:
                listener = EventListener(browser.context, writer)
                listener.install()
                page = browser.open(FORM_PAGE.as_uri())
                listener.attach(page)
                page.wait_for_timeout(150)
                page.evaluate("() => window.open('about:blank', '_blank')")
                page.wait_for_timeout(400)
            writer.close()
            actions = _read_jsonl(Path(tmp) / "actions.jsonl")
            opens = [line for line in actions if line["kind"] == "page_open"]
            self.assertGreaterEqual(len(opens), 2, "новая вкладка не записана")
            self.assertEqual(len({line["page"] for line in opens}), 2)


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


if __name__ == "__main__":
    unittest.main()