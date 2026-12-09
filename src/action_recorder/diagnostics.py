"""check-browser: что на этой машине реально умеет браузер."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .browser import BrowserSession, BrowserSpec
from .config import Settings, redact_path

ICONS = {"ok": "[ ok ]", "warn": "[warn]", "fail": "[FAIL]"}

PROBE_HTML = """<!doctype html>
<html lang="ru">
<head><meta charset="utf-8"><title>action_recorder probe</title></head>
<body>
  <h1 id="title">Проба действия</h1>
  <input id="field" name="field" value="">
  <button id="btn" type="button">Кнопка</button>
  <iframe id="inner" srcdoc="<p id='f'>внутренний фрейм</p>"></iframe>
  <a id="dl" download="probe.txt" href="data:text/plain;charset=utf-8,probe">скачать</a>
</body>
</html>
"""

# Скрипт ставится до навигации и должен выполниться в каждом документе и фрейме.
PROBE_JS = "window.__ar_probe = {href: location.href, t: Date.now()};"


@dataclass(frozen=True)
class Check:
    """Результат одной проверки."""

    name: str
    status: str
    detail: str = ""


def _short(exc: BaseException, limit: int = 300) -> str:
    text = " ".join(str(exc).split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "не установлен"


def check_browser(spec: BrowserSpec, settings: Settings, out=print) -> int:
    """Проверить запуск браузера и ключевые возможности записи.

    Возвращает код выхода: 0 — можно записывать, 1 — нельзя.
    """
    checks: list[Check] = []
    settings.ensure_runtime()
    probe_dir = settings.runtime_dir / "diag"
    probe_dir.mkdir(parents=True, exist_ok=True)

    out(f"action_recorder {_package_version('action-recorder')} | "
        f"Playwright {_package_version('playwright')}")
    out(f"Браузер: {spec.describe()}")
    out("")

    try:
        spec.validate()
    except ValueError as exc:
        checks.append(Check("Параметры браузера", "fail", _short(exc)))
        return _report(checks, out)

    session = BrowserSession(spec, settings.downloads_dir)
    try:
        session.start()
    except Exception as exc:
        checks.append(Check("Запуск браузера", "fail", _short(exc)))
        return _report(checks, out)

    checks.append(Check("Запуск браузера", "ok", f"версия {session.version}"))

    html_path = probe_dir / "probe.html"
    html_path.write_text(PROBE_HTML, encoding="utf-8")
    shot_path = probe_dir / "probe.png"
    download_path = probe_dir / "probe.txt"
    binding_hits: list[str] = []

    try:
        context = session.context
        context.add_init_script(PROBE_JS)
        context.expose_binding(
            "__ar_emit", lambda source, payload: binding_hits.append(str(payload))
        )
        page = session.open(html_path.as_uri())
        page.wait_for_timeout(300)

        main_ok = bool(page.evaluate("Boolean(window.__ar_probe)"))
        checks.append(
            Check(
                "Скрипт записи в основном фрейме",
                "ok" if main_ok else "fail",
                "" if main_ok else "init script не выполнился",
            )
        )

        frames = page.frames
        frame_states = []
        for frame in frames:
            try:
                frame_states.append(bool(frame.evaluate("Boolean(window.__ar_probe)")))
            except Exception:
                frame_states.append(False)
        frames_ok = bool(frame_states) and all(frame_states)
        checks.append(
            Check(
                "Скрипт записи во фреймах",
                "ok" if frames_ok else "warn",
                f"фреймов: {len(frame_states)}, со скриптом: {sum(frame_states)}",
            )
        )

        page.evaluate("__ar_emit({where: 'probe'})")
        page.wait_for_timeout(100)
        checks.append(
            Check(
                "Канал событий в Python",
                "ok" if binding_hits else "fail",
                f"получено: {len(binding_hits)}" if binding_hits else "binding не сработал",
            )
        )

        page.screenshot(path=str(shot_path))
        shot_size = shot_path.stat().st_size if shot_path.exists() else 0
        checks.append(
            Check(
                "Скриншот",
                "ok" if shot_size > 2000 else "fail",
                f"{shot_size} байт",
            )
        )

        try:
            with page.expect_download(timeout=5000) as download_info:
                page.click("#dl")
            download = download_info.value
            download.save_as(str(download_path))
            saved = download_path.exists() and download_path.stat().st_size > 0
            checks.append(
                Check(
                    "Скачивание файла",
                    "ok" if saved else "warn",
                    f"{download_path.name}: {download_path.stat().st_size if saved else 0} байт",
                )
            )
        except Exception as exc:
            checks.append(Check("Скачивание файла", "warn", _short(exc)))

        metrics = page.evaluate(
            "() => ({w: innerWidth, h: innerHeight, dpr: devicePixelRatio,"
            " zoom: visualViewport ? visualViewport.scale : null})"
        )
        checks.append(
            Check(
                "Параметры окна",
                "ok",
                f"{metrics['w']}x{metrics['h']}, DPI {metrics['dpr']}, зум {metrics['zoom']}",
            )
        )
    except Exception as exc:
        checks.append(Check("Проба возможностей", "fail", _short(exc)))
    finally:
        session.close()

    checks.append(Check("Следы пробы", "ok", redact_path(probe_dir)))
    return _report(checks, out)


def _report(checks: list[Check], out) -> int:
    out("")
    for check in checks:
        line = f"{ICONS.get(check.status, '?')} {check.name}"
        if check.detail:
            line += f": {check.detail}"
        out(line)

    failed = [check for check in checks if check.status == "fail"]
    warned = [check for check in checks if check.status == "warn"]
    out("")
    if failed:
        out("Вердикт: этим браузером записывать нельзя.")
        for check in failed:
            out(f"  - {check.name}")
        return 1
    if warned:
        out(f"Вердикт: работает, но с оговорками ({len(warned)}).")
    else:
        out("Вердикт: браузер годится для записи.")
    return 0


def probe_dir(settings: Settings) -> Path:
    """Каталог, куда пишутся файлы самопроверки."""
    return settings.runtime_dir / "diag"
