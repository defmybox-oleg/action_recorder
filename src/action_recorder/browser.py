"""Запуск браузера: свой Chromium, внешний exe или подключение по CDP."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import TracebackType

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

MODES = ("bundled", "exe", "cdp")

GOST_MARKERS = ("gost", "chromium-gost", "chromium_gost")


def _desktop_dirs() -> list[Path]:
    """Все возможные папки рабочего стола, включая OneDrive и русское имя."""
    home = Path.home()
    roots = []
    for base in (home, home / "OneDrive"):
        for name in ("Desktop", "Рабочий стол"):
            candidate = base / name
            if candidate.is_dir():
                roots.append(candidate)
    return roots


def _shortcut_target(shortcut: Path) -> Path | None:
    """Разрешить ярлык Windows в путь через PowerShell."""
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"(New-Object -ComObject WScript.Shell).CreateShortcut('{shortcut}').TargetPath",
            ],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = (result.stdout or "").strip()
    if value and Path(value).is_file():
        return Path(value)
    return None


def _search_gost(folder: Path, depth: int) -> Path | None:
    """Найти chromium-gost.exe в папке, её ярлыке или подпапках."""
    if depth < 0 or not folder.is_dir():
        return None
    try:
        entries = list(folder.iterdir())
    except OSError:
        return None
    inside_gost = any(marker in folder.name.lower() for marker in GOST_MARKERS)
    for entry in entries:
        if entry.is_file() and entry.suffix.lower() == ".exe":
            name = entry.name.lower()
            if any(marker in name for marker in GOST_MARKERS):
                return entry
            if inside_gost and name in {"chrome.exe", "chromium.exe", "browser.exe"}:
                return entry
    for entry in entries:
        if entry.is_file() and entry.suffix.lower() == ".lnk":
            name = entry.name.lower()
            if any(marker in name for marker in GOST_MARKERS):
                target = _shortcut_target(entry)
                if target is not None:
                    return target
    for entry in entries:
        if entry.is_dir():
            found = _search_gost(entry, depth - 1)
            if found is not None:
                return found
    return None


def browser_file() -> Path:
    """Файл, куда запоминается путь к браузеру."""
    from .config import PROJECT_ROOT

    return PROJECT_ROOT / "browser.txt"


def save_browser_path(path: Path | str) -> None:
    try:
        browser_file().write_text(str(path), encoding="utf-8")
    except OSError:
        pass


def find_chromium_gost(roots: list[Path] | None = None, saved: bool = True) -> Path | None:
    """Найти Chromium-Gost: сохранённый путь, ярлык или папку на рабочем столе."""
    if saved:
        path = browser_file()
        if path.is_file():
            try:
                value = path.read_text(encoding="utf-8").strip().strip('"')
            except OSError:
                value = ""
            if value and Path(value).is_file():
                return Path(value)
    search_roots = roots if roots is not None else _desktop_dirs()
    for root in search_roots:
        found = _search_gost(root, depth=4)
        if found is not None:
            return found
    return None



class BrowserError(RuntimeError):
    """Браузер не удалось открыть или подключиться к нему."""


class BrowserSpec:
    """Как именно открывать браузер.

    :param mode: bundled — Chromium от Playwright, exe — внешний браузер,
        cdp — подключение к уже запущенному браузеру.
    :param executable: путь к exe для режима exe.
    :param cdp_url: адрес отладочного порта для режима cdp.
    :param headless: запускать без окна (только для проверок).
    :param locale: язык браузера.
    :param timezone: часовой пояс браузера.
    :param ignore_https_errors: принимать самоподписанные сертификаты.
    """

    __slots__ = (
        "mode",
        "executable",
        "cdp_url",
        "headless",
        "locale",
        "timezone",
        "ignore_https_errors",
    )

    def __init__(
        self,
        mode: str = "bundled",
        executable: str | Path | None = None,
        cdp_url: str = "http://127.0.0.1:9222",
        headless: bool = False,
        locale: str = "ru-RU",
        timezone: str = "Europe/Moscow",
        ignore_https_errors: bool = True,
    ) -> None:
        self.mode = mode
        self.executable = str(executable) if executable else None
        self.cdp_url = cdp_url
        self.headless = headless
        self.locale = locale
        self.timezone = timezone
        self.ignore_https_errors = ignore_https_errors

    def validate(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"неизвестный режим браузера: {self.mode}")
        if self.mode == "exe":
            if not self.executable:
                raise ValueError("для режима exe нужен путь к браузеру")
            if not Path(self.executable).exists():
                raise ValueError(f"браузер не найден: {self.executable}")

    def describe(self) -> str:
        if self.mode == "exe":
            return f"exe: {self.executable}"
        if self.mode == "cdp":
            return f"cdp: {self.cdp_url}"
        return "bundled: Chromium от Playwright"


class BrowserSession:
    """Владеет Playwright, браузером и контекстом на время записи."""

    def __init__(self, spec: BrowserSpec, downloads_dir: Path) -> None:
        self._spec = spec
        self._downloads_dir = Path(downloads_dir)
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._owns_context = False

    def __enter__(self) -> BrowserSession:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        self.close()
        return False

    def start(self) -> None:
        if self._browser is not None:
            return
        self._spec.validate()
        self._downloads_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = sync_playwright().start()
        try:
            if self._spec.mode == "cdp":
                self._browser = self._playwright.chromium.connect_over_cdp(self._spec.cdp_url)
                contexts = self._browser.contexts
                if not contexts:
                    raise BrowserError(
                        "в подключённом браузере нет открытых контекстов: "
                        "открой вкладку и повтори"
                    )
                self._context = contexts[0]
            else:
                launch_kwargs: dict[str, object] = {
                    "headless": self._spec.headless,
                    "args": ["--start-maximized"],
                    "downloads_path": str(self._downloads_dir),
                }
                if self._spec.mode == "exe":
                    launch_kwargs["executable_path"] = self._spec.executable
                self._browser = self._playwright.chromium.launch(**launch_kwargs)
                self._context = self._browser.new_context(
                    no_viewport=True,
                    accept_downloads=True,
                    ignore_https_errors=self._spec.ignore_https_errors,
                    locale=self._spec.locale,
                    timezone_id=self._spec.timezone,
                )
                self._owns_context = True
        except Exception:
            self.close()
            raise

    @property
    def context(self) -> BrowserContext:
        if self._context is None:
            raise BrowserError("браузер не запущен")
        return self._context

    @property
    def version(self) -> str:
        return self._browser.version if self._browser is not None else ""

    @property
    def executable_name(self) -> str:
        """Имя exe браузера — по нему отбираем окна ОС."""
        if self._spec.mode == "exe" and self._spec.executable:
            return Path(self._spec.executable).name
        if self._spec.mode == "cdp":
            return ""
        try:
            if self._playwright is None:
                return ""
            return Path(self._playwright.chromium.executable_path).name
        except Exception:
            return ""

    def open(self, url: str | None = None) -> Page:
        """Открыть новую вкладку и, если задан адрес, перейти на него."""
        page = self.context.new_page()
        if url:
            page.goto(url, wait_until="load")
        return page

    def close(self) -> None:
        if self._owns_context and self._context is not None:
            try:
                self._context.close()
            except Exception:
                pass
        if self._browser is not None and self._spec.mode != "cdp":
            try:
                self._browser.close()
            except Exception:
                pass
        if self._playwright is not None:
            try:
                self._playwright.stop()
            except Exception:
                pass
        self._playwright = None
        self._browser = None
        self._context = None
        self._owns_context = False
