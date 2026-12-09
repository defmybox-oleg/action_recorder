"""Диалоги браузера и скачивания файлов."""

from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import BrowserContext, Dialog, Download, Page

from ..config import Settings
from ..redact import redact_text, redact_url, sanitize_filename
from ..writer import SessionWriter
from .listener import EventListener


class PageObserver:
    """Записывает диалоги и скачивания, не мешая пользователю работать."""

    def __init__(
        self,
        context: BrowserContext,
        writer: SessionWriter,
        listener: EventListener,
        settings: Settings,
    ) -> None:
        self._context = context
        self._writer = writer
        self._listener = listener
        self._settings = settings
        self._downloads = 0

    def install(self) -> None:
        self._context.on("page", self.attach)

    def attach(self, page: Page) -> None:
        page.on("dialog", lambda dialog: self._on_dialog(dialog))
        page.on("download", lambda download: self._on_download(download))

    def _on_dialog(self, dialog: Dialog) -> None:
        page = None
        try:
            page = dialog.page
        except Exception:
            page = None
        try:
            self._listener.event(
                "dialog",
                {
                    "type": dialog.type,
                    "message": redact_text(dialog.message, 2000),
                    "action": self._settings.dialog_action,
                },
                page=page,
            )
        except Exception:
            pass
        try:
            if self._settings.dialog_action == "dismiss":
                dialog.dismiss()
            else:
                dialog.accept()
        except Exception:
            pass

    def _on_download(self, download: Download) -> None:
        name = sanitize_filename(download.suggested_filename, fallback="download")
        relative = f"downloads/{self._downloads:03d}_{name}"
        self._downloads += 1
        path = self._writer.directory / relative
        size: int | None = None
        error: str | None = None
        for attempt in range(2):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                download.save_as(str(path))
                size = path.stat().st_size if path.exists() else None
                error = None
                break
            except Exception as exc:
                error = str(exc)[:200]
                if attempt == 0:
                    time.sleep(0.1)
        page = None
        try:
            page = download.page
        except Exception:
            page = None
        try:
            self._listener.event(
                "download",
                {
                    "name": name,
                    "file": relative,
                    "size": size,
                    "url": redact_url(download.url),
                    "error": error,
                },
                page=page,
            )
        except Exception:
            pass


def downloads_dir(writer: SessionWriter) -> Path:
    """Каталог скачанных файлов внутри сессии."""
    return writer.directory / "downloads"
