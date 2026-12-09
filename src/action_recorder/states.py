"""Состояния страницы: скриншоты, DOM, текст и таблицы с дедупликацией."""

from __future__ import annotations

import gzip
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from playwright.sync_api import Page

from .config import Settings
from .events import now_iso
from .writer import SessionWriter

SNAPSHOT_LIMITS = {
    "maxText": 200_000,
    "maxRows": 200,
}


@dataclass
class Capture:
    """Результат съёмки страницы: снимок из JS плюс байты скриншота."""

    snapshot: dict[str, Any]
    screenshot: bytes | None = None
    error: str | None = None


@dataclass
class State:
    """Одно состояние страницы. Снимки хранятся по хэшу содержимого."""

    id: int
    ts: str
    reason: str
    url: str
    title: str
    t_ms: float = 0.0
    screenshot: str | None = None
    dom: dict[str, Any] | None = None
    text: dict[str, Any] | None = None
    tables: dict[str, Any] | None = None
    viewport: dict[str, Any] = field(default_factory=dict)
    scroll: dict[str, Any] = field(default_factory=dict)
    elements: int = 0
    settled: bool = True
    race: bool = False
    ms: float = 0.0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ts": self.ts,
            "reason": self.reason,
            "url": self.url,
            "title": self.title,
            "t_ms": self.t_ms,
            "screenshot": self.screenshot,
            "dom": self.dom,
            "text": self.text,
            "tables": self.tables,
            "viewport": self.viewport,
            "scroll": self.scroll,
            "elements": self.elements,
            "settled": self.settled,
            "race": self.race,
            "ms": self.ms,
            "error": self.error,
        }


def capture_page(page: Page, settings: Settings) -> Capture:
    """Снять скриншот и структуру страницы. Ошибки не прерывают запись."""
    error: str | None = None
    screenshot: bytes | None = None
    try:
        screenshot = page.screenshot(type="jpeg", quality=settings.screenshot_quality)
    except Exception as exc:
        error = f"скриншот: {exc}"
    snapshot: dict[str, Any] = {}
    try:
        limits = dict(SNAPSHOT_LIMITS)
        limits["maxRows"] = settings.max_table_rows
        limits["maxDom"] = settings.max_dom_bytes
        snapshot = page.evaluate("(opt) => window.__arSnapshot(opt)", limits) or {}
    except Exception as exc:
        error = (error + "; " if error else "") + f"снимок: {exc}"
        snapshot = {"url": getattr(page, "url", ""), "title": ""}
    return Capture(snapshot=snapshot, screenshot=screenshot, error=error)


class StateRecorder:
    """Сохраняет состояния на диск, не повторяя одинаковые снимки."""

    def __init__(
        self,
        settings: Settings,
        writer: SessionWriter,
        capture: Callable[[Page], Capture] | None = None,
        warn: Callable[[str], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._settings = settings
        self._writer = writer
        self._capture = capture or (lambda page: capture_page(page, settings))
        self._warn = warn or (lambda text: None)
        self._clock = clock or (lambda: time.perf_counter() * 1000.0)
        self._seen: set[str] = set()
        self._next_id = 0
        self._bytes = 0
        self._budget = settings.max_total_mb * 1024 * 1024
        self.econom = False
        self.states: list[State] = []

    def capture(
        self,
        page: Page,
        *,
        reason: str = "after",
        settled: bool = True,
        race: bool = False,
    ) -> State:
        started = time.perf_counter()
        state_id = self._next_id
        self._next_id += 1

        try:
            data = self._capture(page)
        except Exception as exc:  # защита от любых сюрпризов браузера
            data = Capture(snapshot={}, error=str(exc))

        snapshot: Mapping[str, Any] = data.snapshot or {}
        state = State(
            id=state_id,
            ts=now_iso(),
            reason=reason,
            url=str(snapshot.get("url") or ""),
            title=str(snapshot.get("title") or ""),
            t_ms=round(self._clock(), 1),
            viewport=dict(snapshot.get("viewport") or {}),
            scroll=dict(snapshot.get("scroll") or {}),
            elements=int(snapshot.get("elements") or 0),
            settled=settled,
            race=race,
            error=data.error,
        )

        if data.screenshot:
            state.screenshot = self._store_screenshot(state_id, data.screenshot)
        if not self.econom:
            self._store_payloads(state, snapshot)
        else:
            state.error = state.error or "экономный режим: снимки не сохраняются"
        self._check_budget(state)

        state.ms = round((time.perf_counter() - started) * 1000, 1)
        self.states.append(state)
        self._writer.write_json(f"states/{state_id:03d}.json", state.to_dict())
        return state

    def _store_screenshot(self, state_id: int, payload: bytes) -> str | None:
        relative = f"screenshots/{state_id:03d}.jpg"
        path = self._writer.directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        self._bytes += len(payload)
        return relative

    def _store(
        self,
        folder: str,
        extension: str,
        content: str,
        *,
        compress: bool = False,
    ) -> tuple[str, str]:
        raw = content.encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()[:12]
        relative = f"{folder}/{digest}{extension}"
        if digest in self._seen:
            return digest, relative
        path = self._writer.directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = gzip.compress(raw) if compress else raw
        path.write_bytes(payload)
        self._seen.add(digest)
        self._bytes += len(payload)
        return digest, relative

    def _store_payloads(self, state: State, snapshot: Mapping[str, Any]) -> None:
        dom = snapshot.get("html")
        if isinstance(dom, str) and dom.strip():
            digest, relative = self._store("dom", ".html.gz", dom, compress=True)
            state.dom = {
                "hash": digest,
                "file": relative,
                "truncated": bool(snapshot.get("truncated")),
                "chars": len(dom),
            }

        text = snapshot.get("text")
        if isinstance(text, str) and text.strip():
            digest, relative = self._store("text", ".txt", text)
            state.text = {"hash": digest, "file": relative, "chars": len(text)}

        tables = snapshot.get("tables")
        if isinstance(tables, list) and tables:
            payload = json.dumps(tables, ensure_ascii=False, separators=(",", ":"))
            digest, relative = self._store("tables", ".json", payload)
            state.tables = {
                "hash": digest,
                "file": relative,
                "count": len(tables),
                "rows": sum(int(table.get("rowCount") or 0) for table in tables),
            }

    def _check_budget(self, state: State) -> None:
        if self.econom or self._bytes <= self._budget:
            return
        self.econom = True
        message = (
            f"Лимит записи {self._settings.max_total_mb} МБ достигнут: "
            "DOM, текст и таблицы больше не сохраняются."
        )
        state.error = state.error or message
        self._warn(message)
