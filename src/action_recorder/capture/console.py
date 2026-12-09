"""Консоль браузера и ошибки страницы в console.jsonl."""

from __future__ import annotations

from typing import Any

from playwright.sync_api import BrowserContext, ConsoleMessage, Error, Page

from ..events import now_iso
from ..redact import redact_text, redact_url
from ..writer import SessionWriter
from .listener import EventListener


class ConsoleRecorder:
    """Пишет сообщения консоли и необработанные ошибки страницы."""

    def __init__(
        self,
        context: BrowserContext,
        writer: SessionWriter,
        listener: EventListener,
    ) -> None:
        self._context = context
        self._writer = writer
        self._listener = listener
        self._seq = 0
        self.count = 0

    def install(self) -> None:
        self._context.on("page", self.attach)

    def attach(self, page: Page) -> None:
        page.on("console", lambda message: self._on_console(page, message))
        page.on("pageerror", lambda error: self._on_error(page, error))

    def _on_console(self, page: Page, message: ConsoleMessage) -> None:
        location: dict[str, Any] = {}
        try:
            location = message.location or {}
        except Exception:
            location = {}
        self._write(
            {
                "ts": now_iso(),
                "page": self._listener.page_id(page),
                "type": message.type,
                "text": redact_text(message.text),
                "url": redact_url(location.get("url")),
                "line": location.get("lineNumber"),
                "column": location.get("columnNumber"),
            }
        )

    def _on_error(self, page: Page, error: Error) -> None:
        stack = ""
        try:
            stack = error.stack or ""
        except Exception:
            stack = ""
        self._write(
            {
                "ts": now_iso(),
                "page": self._listener.page_id(page),
                "type": "pageerror",
                "text": redact_text(str(error)),
                "url": None,
                "line": None,
                "column": None,
                "stack": redact_text(stack),
            }
        )

    def _write(self, record: dict[str, Any]) -> None:
        self._seq += 1
        self.count += 1
        record["seq"] = self._seq
        self._writer.write(record, stream="console.jsonl")
