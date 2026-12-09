"""Упаковка сессии в ZIP: run.json, README.txt и все артефакты."""

from __future__ import annotations

import json
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from . import __version__
from .builder import build_session
from .config import Settings, redact_path
from .writer import slugify

README_TEXT = """action_recorder — запись ручного прохода для сборки автоматизации

Что внутри:
  scenario.json      шаги, селекторы, запасные варианты, ожидания, тайминги
  steps.md           инструкция по шагам
  actions.jsonl      сырые события браузера
  states/            метаданные состояний страницы
  screenshots/       снимок на каждое состояние
  dom/               снимки DOM по хэшу, без повторов
  text/              видимый текст состояний
  tables/            таблицы: заголовки, строки, сортировка
  windows.jsonl      окна ОС и страницы браузера
  network.jsonl      запросы без тел и заголовков
  console.jsonl      консоль и ошибки страницы
  native.jsonl       клики по координатам в системных окнах
  downloads/         файлы, скачанные во время записи
  run.json           окружение, версии, лимиты, счётчики

Важно:
  - Пароли, PIN, токены и поля, похожие на секретные, не сохраняются.
  - Значения обычных текстовых полей сохраняются как есть.
  - Тела сетевых запросов и заголовки не записываются.
  - Перед передачей архива просмотрите его содержимое.

Сценарий: {name}
Дата записи: {started_at}
Шагов в сценарии: {steps}
"""


@dataclass
class PackResult:
    """Итог упаковки."""

    path: Path
    files: int
    bytes: int
    skipped: list[str] = field(default_factory=list)
    warning: str | None = None


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "не установлен"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _collect(session_dir: Path) -> tuple[list[Path], list[str]]:
    files: list[Path] = []
    skipped: list[str] = []
    for path in sorted(session_dir.rglob("*")):
        if not path.is_file() or path.suffix == ".zip":
            continue
        if path.stat().st_size == 0:
            skipped.append(path.relative_to(session_dir).as_posix())
            continue
        files.append(path)
    return files, skipped


def _file_stats(session_dir: Path, files: list[Path]) -> dict[str, Any]:
    by_folder: dict[str, dict[str, int]] = {}
    total = 0
    for path in files:
        size = path.stat().st_size
        total += size
        folder = path.relative_to(session_dir).parent.as_posix()
        bucket = by_folder.setdefault(folder, {"files": 0, "bytes": 0})
        bucket["files"] += 1
        bucket["bytes"] += size
    return {"total_bytes": total, "by_folder": by_folder}


def make_run_meta(
    session_dir: Path,
    settings: Settings,
    files: list[Path],
    skipped: list[str],
    steps: int,
) -> dict[str, Any]:
    """Собрать run.json: окружение без домашних путей."""
    session_meta = _load_json(session_dir / "session.json")
    scenario = _load_json(session_dir / "scenario.json")
    stats = _file_stats(session_dir, files)
    return {
        "schema_version": 1,
        "generator": {
            "name": "action_recorder",
            "version": __version__,
            "python": sys.version.split()[0],
            "playwright": _package_version("playwright"),
        },
        "scenario": {
            "name": session_meta.get("name"),
            "comment": session_meta.get("comment"),
            "params": session_meta.get("params") or {},
            "steps": steps,
            "suggested_repeat": scenario.get("suggested_repeat"),
        },
        "session": {
            "start_url": session_meta.get("start_url"),
            "started_at": session_meta.get("started_at"),
            "duration_sec": session_meta.get("duration_sec"),
            "browser": session_meta.get("browser") or {},
            "counts": session_meta.get("counts") or {},
            "network_events": session_meta.get("network_events"),
            "console_events": session_meta.get("console_events"),
            "native_clicks": session_meta.get("native_clicks"),
            "desktop_shots": session_meta.get("desktop_shots"),
            "states": session_meta.get("states"),
            "econom": session_meta.get("econom"),
        },
        "environment": {
            **(session_meta.get("environment") or {}),
            "root": redact_path(session_dir),
        },
        "limits": {
            "max_total_mb": settings.max_total_mb,
            "max_dom_bytes": settings.max_dom_bytes,
            "max_table_rows": settings.max_table_rows,
            "max_network_events": settings.max_network_events,
            "screenshot_quality": settings.screenshot_quality,
        },
        "files": {
            "count": len(files),
            **stats,
            "skipped_empty": skipped,
        },
    }


def pack_session(
    session_dir: Path,
    out_dir: Path | None = None,
    settings: Settings | None = None,
) -> PackResult:
    """Собрать сценарий (если нужно) и упаковать сессию в ZIP."""
    settings = settings or Settings()
    session_dir = Path(session_dir).resolve()
    if not session_dir.is_dir():
        raise FileNotFoundError(f"каталог сессии не найден: {session_dir}")

    scenario_path = session_dir / "scenario.json"
    if not scenario_path.exists():
        build_session(session_dir, settings)
    scenario = _load_json(scenario_path)
    steps = len(scenario.get("steps") or [])
    session_meta = _load_json(session_dir / "session.json")

    files, skipped = _collect(session_dir)
    run_meta = make_run_meta(session_dir, settings, files, skipped, steps)
    (session_dir / "run.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (session_dir / "README.txt").write_text(
        README_TEXT.format(
            name=session_meta.get("name") or "без названия",
            started_at=session_meta.get("started_at") or "—",
            steps=steps,
        ),
        encoding="utf-8",
    )

    # Второй проход: run.json и README.txt уже на месте и должны войти в счётчики.
    files, skipped = _collect(session_dir)
    run_meta = make_run_meta(session_dir, settings, files, skipped, steps)
    (session_dir / "run.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    target_dir = Path(out_dir) if out_dir else settings.recordings_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    zip_path = _unique_path(target_dir, session_meta.get("name") or session_dir.name)

    with zipfile.ZipFile(
        zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as archive:
        for path in files:
            archive.write(path, arcname=path.relative_to(session_dir).as_posix())

    size = zip_path.stat().st_size
    warning = None
    if size > settings.max_total_mb * 1024 * 1024:
        warning = (
            f"архив {size / 1024 / 1024:.1f} МБ больше лимита "
            f"{settings.max_total_mb} МБ"
        )
    return PackResult(
        path=zip_path,
        files=len(files),
        bytes=size,
        skipped=skipped,
        warning=warning,
    )


def _unique_path(folder: Path, name: str) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    base = f"scenario_{stamp}_{slugify(name)}"
    candidate = folder / f"{base}.zip"
    counter = 2
    while candidate.exists():
        candidate = folder / f"{base}_{counter}.zip"
        counter += 1
    return candidate
