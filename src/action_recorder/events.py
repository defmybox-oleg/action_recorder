"""Сырые события записи."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any


def now_iso() -> str:
    """Локальное время без микросекунд — так его читает человек."""
    return dt.datetime.now().replace(microsecond=0).isoformat()


@dataclass
class RawEvent:
    """Событие браузера ровно в том виде, в каком попало в actions.jsonl."""

    seq: int
    kind: str
    ts: str
    t_ms: float
    page: str
    frame: dict[str, Any]
    url: str
    title: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "kind": self.kind,
            "ts": self.ts,
            "t_ms": round(self.t_ms, 1),
            "page": self.page,
            "frame": self.frame,
            "url": self.url,
            "title": self.title,
            "data": self.data,
        }
