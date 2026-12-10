"""Командная строка action_recorder."""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from pathlib import Path

from . import __version__
from .browser import MODES, BrowserSpec
from .builder import build_session
from .config import PROJECT_ROOT, Settings
from .diagnostics import check_browser
from .pack import pack_session
from .session import RecorderSession


def prepare_environment() -> None:
    """Настроить вывод и путь к браузерам Playwright.

    В exe stdout может быть None, а в консоли — cp866. Юникод из Playwright
    (рамки, стрелки) не должен ронять программу.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if os.name == "nt" and not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        local = os.environ.get("LOCALAPPDATA")
        if local:
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(local) / "ms-playwright")



def parse_params(items: list[str]) -> dict[str, str]:
    """Разобрать повторяемый флаг --param ИМЯ=ЗНАЧЕНИЕ."""
    params: dict[str, str] = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name.strip():
            raise ValueError(f"параметр должен быть в виде ИМЯ=ЗНАЧЕНИЕ: {item!r}")
        params[name.strip()] = value
    return params


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="action_recorder",
        description="Запись ручных действий в браузере для сборки автоматизации.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="каталог проекта (по умолчанию — корень репозитория)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    record = sub.add_parser("record", help="записать проход")
    record.add_argument("--url", required=True, help="стартовый адрес")
    record.add_argument("--name", default=None, help="название сценария")
    record.add_argument("--comment", default=None, help="комментарий к сценарию")
    record.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="ИМЯ=ЗНАЧЕНИЕ",
        help="значение-параметр, которое будет меняться в автоматизации",
    )
    record.add_argument("--browser", choices=MODES, default="bundled")
    record.add_argument("--exe", default=None, help="путь к внешнему браузеру")
    record.add_argument(
        "--cdp",
        default="http://127.0.0.1:9222",
        help="адрес отладочного порта для режима cdp",
    )
    record.add_argument(
        "--native-input",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="записывать клики по координатам в системных окнах",
    )
    record.add_argument(
        "--desktop-shots",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="снимки экрана при появлении системных окон",
    )
    record.add_argument("--headless", action="store_true", help="без окна браузера")
    record.add_argument(
        "--dialogs",
        choices=["accept", "dismiss"],
        default="accept",
        help="что делать с диалогами браузера во время записи",
    )

    pack = sub.add_parser("pack", help="упаковать сессию в ZIP")
    pack.add_argument("dir", help="каталог сессии")
    pack.add_argument("--out", default=None, help="каталог для архива (по умолчанию recordings)")

    build = sub.add_parser("build", help="собрать scenario.json и steps.md из сессии")
    build.add_argument("dir", help="каталог сессии")

    check = sub.add_parser("check-browser", help="проверить, что браузер умеет")
    check.add_argument("--browser", choices=MODES, default="bundled")
    check.add_argument("--exe", default=None, help="путь к внешнему браузеру")
    check.add_argument(
        "--cdp",
        default="http://127.0.0.1:9222",
        help="адрес отладочного порта для режима cdp",
    )
    check.add_argument("--headless", action="store_true", help="без окна браузера")

    sub.add_parser("version", help="версия и окружение")
    sub.add_parser("gui", help="окно управления записью")
    return parser


def _make_settings(args: argparse.Namespace) -> Settings:
    root = Path(args.root).expanduser().resolve() if args.root else PROJECT_ROOT
    return replace(Settings(), root=root)


def main(argv: list[str] | None = None) -> int:
    prepare_environment()
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        # Двойной щелчок по exe — открываем окно, а не ошибку argparse.
        arguments = ["gui"]
    parser = build_parser()
    args = parser.parse_args(arguments)
    settings = _make_settings(args)

    if args.command == "version":
        print(f"action_recorder {__version__}")
        print(f"Python {sys.version.split()[0]}")
        print(f"Корень проекта: {settings.root}")
        return 0

    if args.command == "gui":
        try:
            from .gui.app import run_gui
        except Exception as exc:
            print(f"Окно недоступно: {exc}")
            return 1
        return run_gui(settings)

    if args.command == "check-browser":
        spec = BrowserSpec(
            mode=args.browser,
            executable=args.exe,
            cdp_url=args.cdp,
            headless=args.headless,
            locale=settings.locale,
            timezone=settings.timezone,
        )
        return check_browser(spec, settings)

    if args.command == "record":
        try:
            params = parse_params(args.param)
        except ValueError as exc:
            parser.error(str(exc))
        settings = replace(
            settings,
            dialog_action=args.dialogs,
            native_input=args.native_input,
            desktop_shots=args.desktop_shots,
        )
        spec = BrowserSpec(
            mode=args.browser,
            executable=args.exe,
            cdp_url=args.cdp,
            headless=args.headless,
            locale=settings.locale,
            timezone=settings.timezone,
        )
        try:
            spec.validate()
        except ValueError as exc:
            parser.error(str(exc))
        session = RecorderSession(
            url=args.url,
            settings=settings,
            spec=spec,
            name=args.name,
            comment=args.comment,
            params=params,
        )
        return session.run()

    if args.command in {"build", "pack"}:
        session_dir = Path(args.dir).expanduser()
        if not session_dir.is_dir():
            parser.error(f"каталог сессии не найден: {session_dir}")
        if args.command == "build":
            scenario = build_session(session_dir, settings)
            steps = len(scenario.get("steps") or [])
            print(f"Шагов: {steps}")
            print(f"Сценарий: {session_dir / 'scenario.json'}")
            print(f"Инструкция: {session_dir / 'steps.md'}")
            return 0

        result = pack_session(
            session_dir,
            out_dir=Path(args.out) if args.out else None,
            settings=settings,
        )
        print(f"Файлов: {result.files}, размер: {result.bytes / 1024:.0f} КБ")
        if result.skipped:
            print("Пропущены пустые: " + ", ".join(result.skipped))
        if result.warning:
            print("Внимание: " + result.warning)
        print(f"Архив: {result.path}")
        return 0

    parser.error(f"неизвестная команда: {args.command}")
    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
