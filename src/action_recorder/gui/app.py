"""Минимальная оболочка на tkinter: кнопки вместо команд в терминале."""

from __future__ import annotations

import io
import os
import threading
import time
import tkinter as tk
import traceback
from contextlib import redirect_stdout
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from ..browser import BrowserSpec
from ..config import Settings
from ..diagnostics import check_browser
from ..pack import pack_session
from ..session import RecorderSession

BROWSERS = {
    "Встроенный Chromium": "bundled",
    "Внешний exe (Chromium-Gost)": "exe",
    "Подключиться по CDP": "cdp",
}

MODE_HELP = {
    "bundled": "свой Chromium, ничего указывать не нужно",
    "exe": "путь к chromium-gost.exe",
    "cdp": "адрес порта, по умолчанию http://127.0.0.1:9222",
}


def browser_spec(mode: str, target: str) -> BrowserSpec:
    """Собрать описание браузера по выбору в окне."""
    if mode not in {"bundled", "exe", "cdp"}:
        raise ValueError(f"неизвестный режим браузера: {mode}")
    value = (target or "").strip()
    if mode == "exe":
        if not value:
            raise ValueError("укажи путь к exe браузера")
        if not Path(value).exists():
            raise ValueError(f"браузер не найден: {value}")
        return BrowserSpec(mode="exe", executable=value)
    if mode == "cdp":
        return BrowserSpec(mode="cdp", cdp_url=value or "http://127.0.0.1:9222")
    return BrowserSpec(mode="bundled")


def bundled_chromium_present() -> bool:
    """Есть ли на этой машине Chromium, скачанный Playwright."""
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return False
    root = Path(local) / "ms-playwright"
    try:
        return any(root.glob("chromium-*")) or any(root.glob("chromium_headless_shell-*"))
    except OSError:
        return False


def _mmss(seconds: float) -> str:
    total = int(seconds)
    return f"{total // 60:02d}:{total % 60:02d}"


def write_crash(settings: Settings, text: str) -> Path | None:
    """Сохранить traceback рядом с exe: в оконном режиме консоли нет."""
    try:
        settings.runtime_dir.mkdir(parents=True, exist_ok=True)
        path = settings.runtime_dir / "last_error.txt"
        path.write_text(text, encoding="utf-8")
        return path
    except OSError:
        return None


class Shell:
    """Окно управления одной записью."""

    def __init__(self, root: tk.Tk, settings: Settings) -> None:
        self.root = root
        self.settings = settings
        self.session: RecorderSession | None = None
        self.started_at = 0.0
        self.finished = True
        self.paused = False
        self.block_open = False
        self.zip_path: Path | None = None

        self.url = tk.StringVar(value="")
        self.name = tk.StringVar(value="")
        self.comment = tk.StringVar(value="")
        self.mode = tk.StringVar(value="Встроенный Chromium")
        self.target = tk.StringVar(value="")
        self.status = tk.StringVar(value="Готово")

        self._build()
        self.root.report_callback_exception = self._on_tk_error
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(200, self._tick)

    # --- интерфейс ---------------------------------------------------------

    def _build(self) -> None:
        self.root.title("action_recorder")
        self.root.geometry("620x560")
        self.root.minsize(560, 500)

        frame = ttk.Frame(self.root, padding=10)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="Название").grid(row=0, column=0, sticky="w", pady=2)
        self.name_entry = ttk.Entry(frame, textvariable=self.name)
        self.name_entry.grid(row=0, column=1, columnspan=3, sticky="ew", pady=2)

        ttk.Label(frame, text="Комментарий").grid(row=1, column=0, sticky="w", pady=2)
        self.comment_entry = ttk.Entry(frame, textvariable=self.comment)
        self.comment_entry.grid(row=1, column=1, columnspan=3, sticky="ew", pady=2)

        ttk.Label(frame, text="Адрес").grid(row=2, column=0, sticky="w", pady=2)
        self.url_entry = ttk.Entry(frame, textvariable=self.url)
        self.url_entry.grid(row=2, column=1, columnspan=3, sticky="ew", pady=2)

        ttk.Label(frame, text="Браузер").grid(row=3, column=0, sticky="w", pady=2)
        self.mode_box = ttk.Combobox(
            frame, textvariable=self.mode, values=list(BROWSERS), state="readonly", width=28
        )
        self.mode_box.grid(row=3, column=1, sticky="w", pady=2)
        self.mode_box.bind("<<ComboboxSelected>>", lambda _event: self._mode_changed())
        self.target_entry = ttk.Entry(frame, textvariable=self.target)
        self.target_entry.grid(row=3, column=2, sticky="ew", pady=2)
        self.browse_button = ttk.Button(frame, text="…", width=3, command=self._browse)
        self.browse_button.grid(row=3, column=3, sticky="w", pady=2)
        frame.columnconfigure(2, weight=1)
        self.mode_help = ttk.Label(frame, text=MODE_HELP["bundled"], foreground="#666")
        self.mode_help.grid(row=4, column=1, columnspan=3, sticky="w")

        buttons = ttk.Frame(frame)
        buttons.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(10, 4))
        for column in range(3):
            buttons.columnconfigure(column, weight=1)

        self.start_button = ttk.Button(buttons, text="Записать", command=self._start)
        self.start_button.grid(row=0, column=0, sticky="ew", padx=2)
        self.stop_button = ttk.Button(
            buttons, text="Стоп", command=self._stop, state="disabled"
        )
        self.stop_button.grid(row=0, column=1, sticky="ew", padx=2)
        self.pause_button = ttk.Button(
            buttons, text="Пауза", command=self._toggle_pause, state="disabled"
        )
        self.pause_button.grid(row=0, column=2, sticky="ew", padx=2)

        second = ttk.Frame(frame)
        second.grid(row=6, column=0, columnspan=4, sticky="ew", pady=2)
        for column in range(3):
            second.columnconfigure(column, weight=1)
        self.mark_button = ttk.Button(
            second, text="Здесь человек", command=self._mark, state="disabled"
        )
        self.mark_button.grid(row=0, column=0, sticky="ew", padx=2)
        self.note_button = ttk.Button(
            second, text="Комментарий…", command=self._note, state="disabled"
        )
        self.note_button.grid(row=0, column=1, sticky="ew", padx=2)
        self.drop_button = ttk.Button(
            second, text="Отбросить до этого места", command=self._drop, state="disabled"
        )
        self.drop_button.grid(row=0, column=2, sticky="ew", padx=2)

        third = ttk.Frame(frame)
        third.grid(row=7, column=0, columnspan=4, sticky="ew", pady=2)
        third.columnconfigure(0, weight=1)
        third.columnconfigure(1, weight=1)
        third.columnconfigure(2, weight=1)
        self.block_button = ttk.Button(
            third, text="Блок: начало", command=self._toggle_block, state="disabled"
        )
        self.block_button.grid(row=0, column=0, sticky="ew", padx=2)
        self.pack_button = ttk.Button(
            third, text="Упаковать ZIP", command=self._pack, state="disabled"
        )
        self.pack_button.grid(row=0, column=1, sticky="ew", padx=2)
        self.open_button = ttk.Button(third, text="Открыть папку", command=self._open_folder)
        self.open_button.grid(row=0, column=2, sticky="ew", padx=2)

        ttk.Button(frame, text="Проверить браузер", command=self._check_browser).grid(
            row=8, column=0, columnspan=4, sticky="ew", pady=(6, 2)
        )

        self.topmost = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            frame,
            text="Окно поверх браузера",
            variable=self.topmost,
            command=self._apply_topmost,
        ).grid(row=9, column=0, columnspan=4, sticky="w", pady=(4, 2))
        self._apply_topmost()

        ttk.Label(frame, textvariable=self.status, foreground="#0a6").grid(
            row=10, column=0, columnspan=4, sticky="w", pady=(6, 2)
        )

        self.log = tk.Text(frame, height=9, wrap="word", state="disabled")
        self.log.grid(row=11, column=0, columnspan=4, sticky="nsew", pady=(4, 0))
        frame.rowconfigure(11, weight=1)

        if not bundled_chromium_present():
            self.mode.set("Внешний exe (Chromium-Gost)")
            self._mode_changed()

    def _apply_topmost(self) -> None:
        try:
            self.root.attributes("-topmost", bool(self.topmost.get()))
        except tk.TclError:
            pass

    def _mode_changed(self) -> None:
        mode = BROWSERS.get(self.mode.get(), "bundled")
        self.mode_help.configure(text=MODE_HELP[mode])
        if mode == "bundled":
            self.target.set("")

    def _log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text.rstrip() + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _browse(self) -> None:
        path = filedialog.askopenfilename(
            title="Выбери браузер",
            parent=self.root,
            filetypes=[("Программа", "*.exe"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        self.target.set(path)
        self.mode.set("Внешний exe (Chromium-Gost)")
        self._mode_changed()

    # --- запись ------------------------------------------------------------

    def _start(self) -> None:
        if self.session is not None and self.session.is_running():
            return
        url = self.url.get().strip()
        if not url:
            messagebox.showwarning("Нет адреса", "Введи адрес сайта.")
            return
        try:
            spec = browser_spec(BROWSERS.get(self.mode.get(), "bundled"), self.target.get())
        except ValueError as exc:
            messagebox.showerror("Браузер", str(exc))
            return

        session = RecorderSession(
            url=url,
            settings=self.settings,
            spec=spec,
            name=self.name.get().strip() or None,
            comment=self.comment.get().strip() or None,
            verbose=False,
        )
        try:
            session.start()
        except Exception as exc:
            messagebox.showerror("Запись", f"Не удалось начать: {exc}")
            return

        self.session = session
        self.started_at = time.perf_counter()
        self.finished = False
        self.paused = False
        self.block_open = False
        self.zip_path = None
        self.pause_button.configure(text="Пауза")
        self.block_button.configure(text="Блок: начало")
        self._set_running(True)
        self._log(f"Запись начата: {session.status()['session']}")
        self._log("Браузер открыт. Пройди сценарий руками, потом нажми «Стоп».")

    def _set_running(self, running: bool) -> None:
        state = "normal" if running else "disabled"
        for widget in (
            self.mark_button,
            self.note_button,
            self.drop_button,
            self.pause_button,
            self.block_button,
        ):
            widget.configure(state=state)
        self.stop_button.configure(state=state)
        self.start_button.configure(state="disabled" if running else "normal")
        for widget in (self.name_entry, self.comment_entry, self.url_entry):
            widget.configure(state="disabled" if running else "normal")

    def _stop(self) -> None:
        if self.session is None:
            return
        self.session.request_stop()
        self._log("Остановка…")

    def _toggle_pause(self) -> None:
        if self.session is None:
            return
        self.paused = not self.paused
        self.session.send("p" if self.paused else "r")
        self.pause_button.configure(text="Продолжить" if self.paused else "Пауза")
        self._log("Пауза" if self.paused else "Запись продолжена")

    def _mark(self) -> None:
        if self.session is not None:
            self.session.send("m")
            self._log("Отмечено: здесь действовал человек")

    def _note(self) -> None:
        if self.session is None:
            return
        text = simpledialog.askstring("Комментарий", "Что происходит здесь?", parent=self.root)
        if not text:
            return
        self.session.send("n " + text)
        self._log(f"Комментарий: {text}")

    def _drop(self) -> None:
        if self.session is None:
            return
        if not messagebox.askyesno(
            "Отбросить",
            "Выбросить всё, что записано до этого места? Обычно так убирают логин.",
            parent=self.root,
        ):
            return
        self.session.send("d")
        self._log("Всё до этого места будет отброшено при сборке")

    def _toggle_block(self) -> None:
        if self.session is None:
            return
        self.block_open = not self.block_open
        self.session.send("b" if self.block_open else "e")
        self.block_button.configure(
            text="Блок: конец" if self.block_open else "Блок: начало"
        )
        self._log("Начало повторяющегося блока" if self.block_open else "Конец блока")

    # --- завершение и архив ------------------------------------------------

    def _tick(self) -> None:
        try:
            status = self.session.status() if self.session is not None else None
            if status is not None and status["running"]:
                elapsed = time.perf_counter() - self.started_at
                self.status.set(
                    f"Запись {_mmss(elapsed)} · событий {status['events']}"
                    f" · состояний {status['states']}"
                )
            elif status is not None and not self.finished:
                self._finish(status)
        finally:
            self.root.after(250, self._tick)

    def _finish(self, status: dict) -> None:
        self.finished = True
        if self.session is not None:
            self.session.join(5)
        self._set_running(False)
        self.pack_button.configure(state="normal")
        duration = status.get("duration") or 0
        self.status.set(f"Запись окончена: {_mmss(duration)}")
        self._log(
            f"Запись окончена. Длительность {_mmss(duration)}, "
            f"событий {status.get('events', 0)}, состояний {status.get('states', 0)}."
        )
        if status.get("session"):
            self._log(f"Каталог сессии: {status['session']}")
        if status.get("error"):
            self._log(f"Ошибка: {status['error']}")
            messagebox.showerror("Запись", str(status["error"]), parent=self.root)

    def _pack(self) -> None:
        if self.session is None:
            return
        session_dir = Path(self.session.status().get("session") or "")
        if not session_dir.is_dir():
            messagebox.showerror("Архив", "Каталог сессии не найден.", parent=self.root)
            return
        self._log("Упаковка…")

        def work() -> None:
            try:
                result = pack_session(session_dir, settings=self.settings)
            except Exception as exc:
                self.root.after(0, lambda: self._log(f"Ошибка упаковки: {exc}"))
                return
            self.root.after(0, lambda: self._packed(result))

        threading.Thread(target=work, name="pack", daemon=True).start()

    def _packed(self, result) -> None:
        self.zip_path = result.path
        self._log(f"Архив готов: {result.path}")
        if result.warning:
            self._log("Внимание: " + result.warning)

    def _open_folder(self) -> None:
        folder = self.zip_path.parent if self.zip_path else self.settings.recordings_dir
        if not folder.exists():
            folder = self.settings.runtime_dir
        try:
            os.startfile(str(folder))
        except Exception as exc:
            self._log(f"Не удалось открыть папку: {exc}")

    def _check_browser(self) -> None:
        try:
            spec = browser_spec(BROWSERS.get(self.mode.get(), "bundled"), self.target.get())
        except ValueError as exc:
            messagebox.showerror("Браузер", str(exc), parent=self.root)
            return
        self._log("Проверка браузера…")

        def work() -> None:
            buffer = io.StringIO()
            try:
                with redirect_stdout(buffer):
                    code = check_browser(spec, self.settings)
            except Exception as exc:
                code = 1
                buffer.write(f"Ошибка: {exc}\n")
            text = buffer.getvalue()
            self.root.after(0, lambda: self._checked(code, text))

        threading.Thread(target=work, name="check-browser", daemon=True).start()

    def _checked(self, code: int, text: str) -> None:
        self._log(text)
        self._log("Проверка пройдена" if code == 0 else "Проверка нашла проблемы")

    def _on_close(self) -> None:
        if self.session is not None and self.session.is_running():
            if not messagebox.askyesno(
                "Запись", "Идёт запись. Остановить и закрыть?", parent=self.root
            ):
                return
            self.session.request_stop()
            self.session.join(10)
        self.root.destroy()

    def _on_tk_error(self, exc_type, exc, tb) -> None:
        """Ошибка в обработчике окна: показать и сохранить, иначе она пропадёт."""
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        path = write_crash(self.settings, text)
        message = f"Ошибка: {exc}"
        if path is not None:
            message += f"\n\nПодробности: {path}"
        try:
            self._log(message)
            messagebox.showerror("action_recorder", message, parent=self.root)
        except Exception:
            pass


def run_gui(settings: Settings) -> int:
    """Запустить окно и дождаться закрытия."""
    root = tk.Tk()
    Shell(root, settings)
    root.mainloop()
    return 0
