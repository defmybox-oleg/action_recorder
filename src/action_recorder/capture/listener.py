"""Приём событий из браузера и их запись в actions.jsonl."""

from __future__ import annotations

import time
from collections import Counter
from importlib.resources import files
from typing import Any

from playwright.sync_api import BrowserContext, Frame, Page

from ..events import RawEvent, now_iso
from ..writer import SessionWriter


def recorder_script() -> str:
    """Прочитать скрипт слушателя из пакета."""
    return files("action_recorder").joinpath("js", "recorder.js").read_text(encoding="utf-8")


def snapshot_script() -> str:
    """Скрипт снимка состояния и ожидания стабилизации."""
    return files("action_recorder").joinpath("js", "snapshot.js").read_text(encoding="utf-8")


def _index_in_parent(frame: Frame) -> int:
    parent = frame.parent_frame
    if parent is None:
        return 0
    try:
        return parent.child_frames.index(frame)
    except ValueError:
        return -1


def frame_info(frame: Frame) -> dict[str, Any]:
    """Описать фрейм так, чтобы его можно было найти при воспроизведении."""
    if frame.parent_frame is None:
        return {"index": 0, "name": None, "url": frame.url, "depth": 0, "path": []}
    ancestors: list[dict[str, Any]] = []
    node = frame.parent_frame
    while node is not None:
        ancestors.insert(
            0,
            {
                "index": _index_in_parent(node),
                "name": node.name or None,
                "url": node.url,
            },
        )
        node = node.parent_frame
    return {
        "index": _index_in_parent(frame),
        "name": frame.name or None,
        "url": frame.url,
        "depth": len(ancestors),
        "path": ancestors,
    }


class EventListener:
    """Ставит скрипт записи в браузер и складывает события на диск."""

    def __init__(self, context: BrowserContext, writer: SessionWriter) -> None:
        self._context = context
        self._writer = writer
        self._started = time.perf_counter()
        self._seq = 0
        self._page_ids: dict[int, str] = {}
        self._attached: set[int] = set()
        self._last_page: Page | None = None
        self._pending = 0
        self._claimed = 0
        self._last_action_at = self._started
        self.enabled = True
        self.counts: Counter[str] = Counter()

    def install(self) -> None:
        self._context.add_init_script(recorder_script())
        self._context.add_init_script(snapshot_script())
        self._context.expose_binding("__ar_emit", self._on_event)
        self._context.on("page", self._on_new_page)

    def attach(self, page: Page) -> None:
        self._last_page = page
        self._page_id(page)
        key = id(page)
        if key in self._attached:
            return
        self._attached.add(key)
        page.on("framenavigated", lambda frame: self._on_navigation(page, frame))
        page.on("close", lambda: self._record("page_close", page, None, {}, page.url, ""))

    def mark(self, name: str, note: str = "") -> None:
        """Отметка оператора: человек, пауза, граница блока, точка отсечения."""
        url = self._last_page.url if self._last_page is not None else ""
        self._record("mark", self._last_page, None, {"mark": name, "note": note}, url, "")

    def close(self) -> None:
        self._writer.close()

    def _elapsed_ms(self) -> float:
        return (time.perf_counter() - self._started) * 1000

    def _page_id(self, page: Page) -> str:
        key = id(page)
        if key not in self._page_ids:
            self._page_ids[key] = f"p{len(self._page_ids) + 1}"
        return self._page_ids[key]

    def page_id(self, page: Page) -> str:
        """Публичный идентификатор страницы для других слушателей."""
        return self._page_id(page)

    def event(self, kind: str, data: dict[str, Any], page: Page | None = None) -> None:
        """Записать событие, пришедшее не из JS (диалог, скачивание)."""
        target = page or self._last_page
        url = ""
        try:
            url = target.url if target is not None else ""
        except Exception:
            url = ""
        self._record(kind, target, None, data, url, "")

    def _record(
        self,
        kind: str,
        page: Page | None,
        frame: Frame | None,
        data: dict[str, Any],
        url: str,
        title: str,
    ) -> None:
        self._seq += 1
        event = RawEvent(
            seq=self._seq,
            kind=kind,
            ts=now_iso(),
            t_ms=self._elapsed_ms(),
            page=self._page_id(page) if page is not None else "",
            frame=frame_info(frame) if frame is not None else {"index": 0, "depth": 0, "path": []},
            url=url,
            title=title,
            data=data,
        )
        self.counts[kind] += 1
        if kind not in {"mark", "page_open", "page_close"}:
            self._pending += 1
            self._last_action_at = time.perf_counter()
        self._writer.write(event.to_dict())

    def pending(self) -> int:
        """Сколько действий накопилось с прошлого снимка состояния."""
        return self._pending

    @property
    def last_action_at(self) -> float:
        return self._last_action_at

    @property
    def started_at(self) -> float:
        """Момент создания слушателя: общая точка отсчёта t_ms."""
        return self._started

    @property
    def last_page(self) -> Page | None:
        """Вкладка, где было последнее действие или переход."""
        return self._last_page

    def claim_pending(self) -> tuple[int, int] | None:
        """Забрать диапазон seq, который попадёт в следующий снимок."""
        if not self._pending:
            return None
        start = self._claimed + 1
        self._claimed = self._seq
        self._pending = 0
        return (start, self._claimed)

    def _on_event(self, source: dict[str, Any], payload: dict[str, Any]) -> None:
        if not self.enabled or not isinstance(payload, dict):
            return
        page = source.get("page")
        frame = source.get("frame")
        if page is not None:
            self._last_page = page
        data = {
            key: value
            for key, value in payload.items()
            if key not in {"kind", "t", "href", "title", "doc"}
        }
        if isinstance(payload.get("doc"), dict):
            data["doc"] = payload["doc"]
        self._record(
            str(payload.get("kind") or "unknown"),
            page,
            frame,
            data,
            str(payload.get("href") or ""),
            str(payload.get("title") or ""),
        )

    def _on_navigation(self, page: Page, frame: Frame) -> None:
        if not self.enabled:
            return
        if frame.parent_frame is not None:
            return
        self._last_page = page
        self._record("navigate", page, frame, {"url": frame.url}, frame.url, "")

    def _on_new_page(self, page: Page) -> None:
        self._page_id(page)
        self.attach(page)
        self._record("page_open", page, None, {"url": page.url}, page.url, "")
