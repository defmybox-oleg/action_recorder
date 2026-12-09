"""Сетевой лог: без тел и заголовков запросов."""

from __future__ import annotations

import time
from typing import Any

from playwright.sync_api import BrowserContext, Request, Response

from ..events import now_iso
from ..redact import redact_url
from ..writer import SessionWriter


class NetworkRecorder:
    """Пишет network.jsonl: метод, адрес, статус, тип, размер и время."""

    def __init__(self, context: BrowserContext, writer: SessionWriter, limit: int = 5000) -> None:
        self._context = context
        self._writer = writer
        self._limit = limit
        self._starts: dict[int, float] = {}
        self._seq = 0
        self.count = 0
        self._limited = False

    def install(self) -> None:
        self._context.on("request", self._on_request)
        self._context.on("response", self._on_response)
        self._context.on("requestfailed", self._on_failed)

    def _on_request(self, request: Request) -> None:
        self._starts[id(request)] = time.perf_counter()

    def _on_response(self, response: Response) -> None:
        request = response.request
        started = self._starts.pop(id(request), None)
        headers: dict[str, str] = {}
        try:
            headers = response.headers or {}
        except Exception:
            headers = {}
        size = headers.get("content-length")
        self._write(
            {
                "ts": now_iso(),
                "method": request.method,
                "url": redact_url(request.url),
                "status": response.status,
                "resource_type": request.resource_type,
                "mime": headers.get("content-type"),
                "size": int(size) if size and size.isdigit() else None,
                "ms": _elapsed(started),
                "failed": False,
            }
        )

    def _on_failed(self, request: Request) -> None:
        started = self._starts.pop(id(request), None)
        failure = None
        try:
            failure = request.failure
        except Exception:
            failure = None
        self._write(
            {
                "ts": now_iso(),
                "method": request.method,
                "url": redact_url(request.url),
                "status": 0,
                "resource_type": request.resource_type,
                "mime": None,
                "size": None,
                "ms": _elapsed(started),
                "failed": True,
                "error": str(failure)[:200] if failure else None,
            }
        )

    def _write(self, record: dict[str, Any]) -> None:
        if self.count >= self._limit:
            if not self._limited:
                self._limited = True
                self._writer.write(
                    {"kind": "limit", "note": f"лог сети ограничен {self._limit} записями"},
                    stream="network.jsonl",
                )
            return
        self._seq += 1
        self.count += 1
        record["seq"] = self._seq
        self._writer.write(record, stream="network.jsonl")


def _elapsed(started: float | None) -> float | None:
    if started is None:
        return None
    return round((time.perf_counter() - started) * 1000, 1)
