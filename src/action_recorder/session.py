"""Оркестрация записи: браузер в фоне, команды из терминала или окна."""

from __future__ import annotations

import platform
import queue
import sys
import threading
import time
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from playwright.sync_api import Page

from .browser import BrowserSession, BrowserSpec
from .capture.console import ConsoleRecorder
from .capture.desktop import grab_screen, pillow_available
from .capture.listener import EventListener
from .capture.native import NativeInputRecorder
from .capture.network import NetworkRecorder
from .capture.page_observer import PageObserver
from .capture.windows import DIALOG_CLASSES, WindowsProbe
from .config import Settings
from .console import HELP, Command, parse_command
from .events import now_iso
from .states import StateRecorder
from .writer import SessionDir, SessionWriter, make_session_dir

PROMPT = "rec> "


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "не установлен"


class RecorderSession:
    """Одна запись: браузер в рабочем потоке, управление — в главном."""

    def __init__(
        self,
        *,
        url: str,
        settings: Settings,
        spec: BrowserSpec,
        name: str | None = None,
        comment: str | None = None,
        params: dict[str, str] | None = None,
        verbose: bool = True,
    ) -> None:
        self._url = url
        self._settings = settings
        self._spec = spec
        self._name = name
        self._comment = comment
        self._params = params or {}
        self._verbose = verbose

        self._commands: queue.Queue[Command] = queue.Queue()
        self._stop = threading.Event()
        self._listener: EventListener | None = None
        self._states: StateRecorder | None = None
        self._network: NetworkRecorder | None = None
        self._console_log: ConsoleRecorder | None = None
        self._observer: PageObserver | None = None
        self._windows: WindowsProbe | None = None
        self._native: NativeInputRecorder | None = None
        self._known_windows: set[int] = set()
        self._desktop_shots = 0
        self._pillow_warned = False
        self._browser: BrowserSession | None = None
        self._writer: SessionWriter | None = None
        self._session: SessionDir | None = None
        self._page: Page | None = None
        self._worker: threading.Thread | None = None
        self._error: BaseException | None = None
        self._duration = 0.0
        self._status: dict[str, Any] = {
            "events": 0,
            "states": 0,
            "duration": 0.0,
            "phase": "idle",
            "error": None,
        }

    # --- управление --------------------------------------------------------

    def start(self) -> SessionDir:
        """Подготовить каталог сессии и запустить запись в фоне."""
        if self.is_running():
            raise RuntimeError("запись уже идёт")
        session = make_session_dir(self._settings, self._name or self._url)
        self._session = session
        writer = SessionWriter(session.path)
        writer.open()
        self._writer = writer
        writer.write_json("session.json", self._meta(ended=False))
        self._status.update(phase="recording", error=None, events=0, states=0)
        self._worker = threading.Thread(
            target=self._work, name="action-recorder", daemon=True
        )
        self._worker.start()
        return session

    def run(self) -> int:
        """Консольный режим: запись плюс команды из stdin."""
        session = self.start()
        if self._verbose:
            self._print_header(session)
        try:
            self._read_commands()
        except KeyboardInterrupt:
            print()
        finally:
            self._stop.set()
            self.join()
        if self._error is not None and self._verbose:
            print(f"\nОшибка записи: {self._error}")
        if self._verbose:
            self._print_summary()
        return 0 if self._error is None else 1

    def join(self, timeout: float = 30.0) -> None:
        if self._worker is not None:
            self._worker.join(timeout=timeout)

    def request_stop(self) -> None:
        self._stop.set()

    def send(self, text: str) -> bool:
        """Отправить команду оператора так, как будто её ввели в терминале."""
        try:
            command = parse_command(text)
        except ValueError:
            return False
        if command is None:
            return False
        if command.name == "stop":
            self.request_stop()
        else:
            self._commands.put(command)
        return True

    def is_running(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def status(self) -> dict[str, Any]:
        payload = dict(self._status)
        payload["running"] = self.is_running()
        payload["session"] = str(self._session.path) if self._session else None
        payload["error"] = str(self._error) if self._error is not None else None
        return payload

    @property
    def session_dir(self) -> SessionDir | None:
        return self._session

    # --- главный поток: команды терминала ---------------------------------

    def _read_commands(self) -> None:
        while not self._stop.is_set():
            try:
                line = input(PROMPT)
            except (EOFError, KeyboardInterrupt):
                print()
                return
            try:
                command = parse_command(line)
            except ValueError as exc:
                print(f"  {exc}")
                continue
            if command is None:
                print()
                print(HELP)
                continue
            if command.name == "stop":
                print("  остановка…")
                self._stop.set()
                return
            self._commands.put(command)

    # --- рабочий поток: браузер и снимки ----------------------------------

    def _work(self) -> None:
        session = self._session
        writer = self._writer
        if session is None or writer is None:
            return
        started = time.perf_counter()
        browser = BrowserSession(self._spec, self._settings.downloads_dir)
        self._browser = browser
        try:
            browser.start()
            self._windows = WindowsProbe(browser.executable_name)
            listener = EventListener(browser.context, writer)
            self._listener = listener
            listener.install()

            network = NetworkRecorder(
                browser.context, writer, limit=self._settings.max_network_events
            )
            self._network = network
            network.install()
            console = ConsoleRecorder(browser.context, writer, listener)
            self._console_log = console
            console.install()
            observer = PageObserver(browser.context, writer, listener, self._settings)
            self._observer = observer
            observer.install()

            states = StateRecorder(
                self._settings,
                writer,
                warn=self._warn,
                clock=lambda: (time.perf_counter() - listener.started_at) * 1000.0,
            )
            self._states = states

            page = browser.open(self._url)
            self._page = page
            listener.attach(page)
            self._start_native(session)
            self._initial_state(page, listener, states)

            while not self._stop.is_set():
                self._pump(page, listener, states)
                self._drain_commands(listener)
                page.wait_for_timeout(50)

            self._drain_commands(listener)
            self._final_state(page, listener, states)
        except Exception as exc:
            self._error = exc
            if self._verbose:
                print(f"\n  ошибка: {exc}")
        finally:
            self._duration = time.perf_counter() - started
            if self._native is not None:
                self._native.stop()
            writer.write_json("session.json", self._meta(ended=True))
            writer.close()
            pointer = self._settings.last_session_file
            pointer.parent.mkdir(parents=True, exist_ok=True)
            pointer.write_text(str(session.path), encoding="utf-8")
            browser.close()
            self._status.update(
                phase="finished",
                duration=round(self._duration, 1),
                error=str(self._error) if self._error is not None else None,
            )
            self._refresh_counts()

    def _initial_state(self, page: Page, listener: EventListener, states: StateRecorder) -> None:
        settled = self._settle(page)
        state = states.capture(page, reason="initial", settled=settled)
        # Первая навигация не должна рождать второй снимок: он уже снят.
        listener.claim_pending()
        self._timeline(state, 0, 0, settled, initial=True)
        self._observe_windows(state)
        self._refresh_counts()

    def _pump(self, page: Page, listener: EventListener, states: StateRecorder) -> None:
        if listener.pending() == 0:
            return
        quiet = self._settings.state_quiet_ms / 1000
        if time.perf_counter() - listener.last_action_at < quiet:
            return
        claimed = listener.claim_pending()
        target = self._capture_page() or page
        settled = self._settle(target)
        state = states.capture(target, settled=settled, race=listener.pending() > 0)
        if claimed is not None:
            self._timeline(state, claimed[0], claimed[1], settled)
        self._observe_windows(state)
        self._refresh_counts()

    def _final_state(self, page: Page, listener: EventListener, states: StateRecorder) -> None:
        claimed = listener.claim_pending()
        if claimed is None:
            return
        target = self._capture_page() or page
        settled = self._settle(target)
        state = states.capture(target, reason="final", settled=settled)
        self._timeline(state, claimed[0], claimed[1], settled)
        self._observe_windows(state)
        self._refresh_counts()

    def _capture_page(self) -> Page | None:
        """Вкладка, где было последнее действие; иначе — стартовая."""
        page = self._listener.last_page if self._listener is not None else None
        if page is not None:
            try:
                if not page.is_closed():
                    return page
            except Exception:
                pass
        return self._page

    def _refresh_counts(self) -> None:
        events = sum(self._listener.counts.values()) if self._listener else 0
        states = len(self._states.states) if self._states else 0
        self._status.update(events=events, states=states)

    def _timeline(
        self,
        state: Any,
        seq_from: int,
        seq_to: int,
        settled: bool,
        initial: bool = False,
    ) -> None:
        if self._writer is None:
            return
        record = {
            "state": state.id,
            "seq_from": seq_from,
            "seq_to": seq_to,
            "settled": settled,
            "race": state.race,
            "ms": state.ms,
        }
        if initial:
            record["reason"] = "initial"
        self._writer.write(record, stream="timeline.jsonl")

    def _settle(self, page: Page) -> bool:
        try:
            result = page.evaluate(
                "(opt) => (window.__arSettle ? window.__arSettle(opt) : {settled: false})",
                {
                    "quiet": self._settings.settle_quiet_ms,
                    "timeout": self._settings.settle_timeout_ms,
                },
            )
        except Exception:
            return False
        return bool((result or {}).get("settled"))

    def _drain_commands(self, listener: EventListener) -> None:
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return
            self._handle(command, listener)

    def _handle(self, command: Command, listener: EventListener) -> None:
        name = command.name
        if name == "mark":
            listener.mark("human")
            self._say("  отмечено: здесь действовал человек")
        elif name == "note":
            listener.mark("note", command.arg)
            self._say(f"  комментарий: {command.arg}")
        elif name == "pause":
            listener.mark("pause_start")
            listener.enabled = False
            self._say("  пауза: события не пишутся")
        elif name == "resume":
            listener.enabled = True
            listener.mark("pause_end")
            self._say("  запись продолжена")
        elif name == "drop":
            listener.mark("drop")
            self._say("  всё до этого места будет отброшено при сборке")
        elif name == "begin":
            listener.mark("block_begin")
            self._say("  начало повторяющегося блока")
        elif name == "end":
            listener.mark("block_end")
            self._say("  конец повторяющегося блока")

    def _say(self, text: str) -> None:
        if self._verbose:
            print(text)

    def _start_native(self, session: SessionDir) -> None:
        if not self._settings.native_input or self._windows is None:
            return
        recorder = NativeInputRecorder(session.path / "native.jsonl", self._windows)
        try:
            recorder.start()
        except Exception as exc:
            self._warn(f"запись кликов в системных окнах недоступна: {exc}")
            return
        self._native = recorder

    def _observe_windows(self, state: Any) -> None:
        """Записать окна ОС и, при необходимости, снимок экрана."""
        if self._windows is None or self._writer is None:
            return
        try:
            windows = self._windows.snapshot()
        except Exception:
            return
        pages: list[dict[str, Any]] = []
        try:
            if self._browser is not None:
                for page in self._browser.context.pages:
                    title = ""
                    try:
                        title = page.title()
                    except Exception:
                        title = ""
                    identifier = self._listener.page_id(page) if self._listener else ""
                    pages.append({"id": identifier, "url": page.url, "title": title})
        except Exception:
            pages = []
        self._writer.write(
            {"state": state.id, "ts": now_iso(), "windows": windows, "pages": pages},
            stream="windows.jsonl",
        )
        handles = {window["hwnd"] for window in windows}
        new_dialogs = [
            window
            for window in windows
            if window["hwnd"] not in self._known_windows and window["class"] in DIALOG_CLASSES
        ]
        self._known_windows |= handles
        if new_dialogs and self._settings.desktop_shots:
            self._desktop_shot(state.id)

    def _desktop_shot(self, state_id: int) -> None:
        if self._writer is None:
            return
        if not pillow_available():
            if not self._pillow_warned:
                self._pillow_warned = True
                self._warn("Pillow не установлен: снимки экрана для системных окон не делаются")
            return
        relative = f"desktop/{state_id:03d}_{self._desktop_shots:02d}.png"
        if grab_screen(self._writer.directory / relative):
            self._desktop_shots += 1

    def _warn(self, text: str) -> None:
        self._say(f"  внимание: {text}")

    # --- служебное ---------------------------------------------------------

    def _meta(self, *, ended: bool) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": 1,
            "state": "finished" if ended else "recording",
            "name": self._name,
            "comment": self._comment,
            "params": self._params,
            "start_url": self._url,
            "started_at": self._session.created_at if self._session else None,
            "duration_sec": round(self._duration, 1) if ended else None,
            "browser": {
                "mode": self._spec.mode,
                "headless": self._spec.headless,
                "version": self._browser.version if self._browser is not None else None,
            },
            "environment": {
                "os": platform.platform(),
                "python": sys.version.split()[0],
                "playwright": _package_version("playwright"),
                "locale": self._settings.locale,
                "timezone": self._settings.timezone,
            },
        }
        if self._listener is not None:
            payload["counts"] = dict(self._listener.counts)
        if self._network is not None:
            payload["network_events"] = self._network.count
        if self._console_log is not None:
            payload["console_events"] = self._console_log.count
        if self._states is not None:
            payload["states"] = len(self._states.states)
            payload["econom"] = self._states.econom
        if self._native is not None:
            payload["native_clicks"] = self._native.count
        payload["desktop_shots"] = self._desktop_shots
        return payload

    def _print_header(self, session: SessionDir) -> None:
        print("Запись начата.")
        print(f"Адрес: {self._url}")
        if self._name:
            print(f"Название: {self._name}")
        print(f"Браузер: {self._spec.describe()}")
        print(f"Каталог сессии: {session.path}")
        print()
        print(HELP)
        print()

    def _print_summary(self) -> None:
        print()
        print(f"Запись окончена. Длительность: {_duration_text(self._duration)}.")
        if self._listener is not None:
            print(f"Событий: {sum(self._listener.counts.values())}")
            if self._listener.counts:
                kinds = ", ".join(
                    f"{kind} {count}" for kind, count in self._listener.counts.most_common()
                )
                print(f"  {kinds}")
        if self._states is not None:
            print(f"Состояний: {len(self._states.states)}")
            if self._states.econom:
                print("  включён экономный режим: снимки DOM и текста не сохранялись")
        if self._session is not None:
            print(f"Каталог сессии: {self._session.path}")
        if self._error is not None:
            print("Запись завершилась с ошибкой, но артефакты сохранены.")


def _duration_text(seconds: float) -> str:
    total = int(seconds)
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours} ч {minutes} мин {secs} с"
    if minutes:
        return f"{minutes} мин {secs} с"
    return f"{secs} с"
