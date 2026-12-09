"""Инкрементальная запись артефактов на диск.

Всё пишется сразу и с flush: если процесс упадёт, запись останется.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

from .config import Settings

_SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def slugify(text: str | None, fallback: str = "session") -> str:
    """Привести название к безопасному имени каталога."""
    slug = _SLUG_RE.sub("-", (text or "").strip()).strip("-._")
    return slug[:60] or fallback


@dataclass
class SessionDir:
    """Каталог одной сессии записи."""

    path: Path
    created_at: str


def make_session_dir(settings: Settings, name: str | None = None) -> SessionDir:
    """Создать уникальный каталог сессии внутри runtime/sessions."""
    created = datetime.now()
    base = f"{created:%Y-%m-%d_%H%M%S}_{slugify(name)}"
    sessions = settings.sessions_dir
    sessions.mkdir(parents=True, exist_ok=True)
    candidate = sessions / base
    counter = 2
    while candidate.exists():
        candidate = sessions / f"{base}_{counter}"
        counter += 1
    candidate.mkdir(parents=True)
    return SessionDir(path=candidate, created_at=created.replace(microsecond=0).isoformat())


class SessionWriter:
    """Пишет JSONL и JSON-файлы сессии, не держа их в памяти."""

    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self._handles: dict[str, TextIO] = {}

    def open(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)

    def write(self, record: dict[str, Any], stream: str = "actions.jsonl") -> None:
        """Дописать одну строку JSONL."""
        handle = self._handles.get(stream)
        if handle is None:
            path = self.directory / stream
            handle = path.open("a", encoding="utf-8", newline="\n")
            self._handles[stream] = handle
        handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        handle.write("\n")
        handle.flush()

    def write_json(self, name: str, payload: dict[str, Any]) -> None:
        """Перезаписать JSON-файл целиком (метаданные сессии)."""
        path = self.directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def close(self) -> None:
        for handle in self._handles.values():
            try:
                handle.close()
            except OSError:
                pass
        self._handles.clear()

    def __enter__(self) -> SessionWriter:
        self.open()
        return self

    def __exit__(self, *exc_info: object) -> bool:
        self.close()
        return False
