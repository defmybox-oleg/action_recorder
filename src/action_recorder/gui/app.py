"""Минимальное окно: две кнопки, без адреса и настроек."""

from __future__ import annotations

import os
import threading
import time
import tkinter as tk
import traceback
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ..browser import BrowserSpec, find_chromium_gost, save_browser_path
from ..config import Settings
from ..pack import pack_session
from ..session import RecorderSession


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
    """Окно с кнопками «Записать» и «Стоп»."""

    def __init__(self, root: tk.Tk, settings: Settings) -> None:
        self.root = root
        self.settings = settings
        self.session: RecorderSession | None = None
        self.started_at = 0.0
        self.finished = True
        self.packing = False
        self.stopping = False
        self.zip_path: Path | None = None
        self.status = tk.StringVar(value="Нажми «Записать»")
        self.hint = tk.StringVar(value="")

        self._build()
        self.root.report_callback_exception = self._on_tk_error
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(300, self._tick)

    # --- интерфейс ---------------------------------------------------------

    def _build(self) -> None:
        self.root.title("Запись действий")
        self.root.geometry("470x250+40+40")
        self.root.resizable(False, False)
        try:
            self.root.attributes("-topmost", True)
        except tk.TclError:
            pass

        frame = ttk.Frame(self.root, padding=18)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame,
            text="Нажми «Записать». Откроется браузер — зайди на сайт сам, как обычно.",
            wraplength=430,
        ).pack(anchor="w")

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=16)
        self.start_button = ttk.Button(buttons, text="Записать", command=self._start)
        self.start_button.pack(side="left", expand=True, fill="x", padx=(0, 6), ipady=8)
        self.stop_button = ttk.Button(
            buttons, text="Стоп", command=self._stop, state="disabled"
        )
        self.stop_button.pack(side="left", expand=True, fill="x", padx=(6, 0), ipady=8)

        ttk.Label(frame, textvariable=self.status, foreground="#0a6", wraplength=430).pack(
            anchor="w"
        )
        ttk.Label(frame, textvariable=self.hint, foreground="#666", wraplength=430).pack(
            anchor="w", pady=(8, 0)
        )

    # --- запись ------------------------------------------------------------

    def _start(self) -> None:
        if self.session is not None and self.session.is_running():
            return
        spec = self._pick_browser()
        if spec is None:
            return

        session = RecorderSession(
            url="about:blank",
            settings=self.settings,
            spec=spec,
            name=f"Запись {datetime.now():%Y-%m-%d %H:%M}",
            verbose=False,
        )
        try:
            session.start()
        except Exception as exc:
            self._fail("Не удалось начать запись", exc)
            return

        self.session = session
        self.started_at = time.perf_counter()
        self.finished = False
        self.packing = False
        self.stopping = False
        self.zip_path = None
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status.set("Браузер открывается…")
        self._log("Запись начата")

    def _pick_browser(self) -> BrowserSpec | None:
        found = find_chromium_gost()
        if found is not None:
            self.hint.set(f"Браузер: {found}")
            return BrowserSpec(mode="exe", executable=found)
        if bundled_chromium_present():
            self.hint.set("Браузер: встроенный Chromium")
            return BrowserSpec(mode="bundled")

        self.status.set("Не нашёл Chromium-Gost")
        chosen = filedialog.askopenfilename(
            title="Где chromium-gost.exe?",
            parent=self.root,
            filetypes=[("Программа", "*.exe")],
        )
        if not chosen:
            self.status.set("Нажми «Записать»")
            return None
        save_browser_path(chosen)
        self.hint.set(f"Браузер: {chosen}")
        return BrowserSpec(mode="exe", executable=chosen)

    def _stop(self) -> None:
        if self.session is None:
            return
        self.stopping = True
        self.session.request_stop()
        self.stop_button.configure(state="disabled")
        self.status.set("Останавливаюсь…")
        self._log("Команда стоп")

    # --- завершение и архив ------------------------------------------------

    def _tick(self) -> None:
        try:
            if self.session is not None:
                status = self.session.status()
                if status["running"]:
                    if not self.stopping:
                        elapsed = time.perf_counter() - self.started_at
                        self.status.set(f"Идёт запись {_mmss(elapsed)}")
                elif not self.finished and not self.packing:
                    self._finish(status)
        finally:
            self.root.after(300, self._tick)

    def _finish(self, status: dict) -> None:
        self.finished = True
        if self.session is not None:
            self.session.join(5)
        if status.get("error"):
            self._fail("Запись остановилась с ошибкой", status["error"])
            return

        self.packing = True
        self.status.set("Собираю архив…")
        session_dir = Path(status.get("session") or "")
        self._log(f"Запись окончена: {session_dir}")

        def work() -> None:
            try:
                result = pack_session(session_dir, settings=self.settings)
            except Exception as exc:
                self.root.after(0, lambda: self._fail("Не удалось собрать архив", exc))
                return
            self.root.after(0, lambda: self._packed(result))

        threading.Thread(target=work, name="pack", daemon=True).start()

    def _packed(self, result) -> None:
        self.packing = False
        self.zip_path = result.path
        self.start_button.configure(state="normal")
        self.status.set(f"Готово: {result.path.name}")
        self.hint.set(f"Архив: {result.path}")
        self._log(f"Архив готов: {result.path}")
        try:
            os.startfile(str(result.path.parent))
        except OSError:
            pass

    def _fail(self, title: str, exc: object) -> None:
        self.packing = False
        self.finished = True
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.status.set(title)
        text = f"{title}: {exc}"
        path = write_crash(self.settings, text)
        message = text
        if path is not None:
            message += f"\n\nПодробности: {path}"
        self._log(text)
        try:
            messagebox.showerror("action_recorder", message, parent=self.root)
        except Exception:
            pass

    def _log(self, text: str) -> None:
        try:
            self.settings.runtime_dir.mkdir(parents=True, exist_ok=True)
            with (self.settings.runtime_dir / "log.txt").open("a", encoding="utf-8") as handle:
                handle.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {text}\n")
        except OSError:
            pass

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
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        path = write_crash(self.settings, text)
        message = f"Ошибка: {exc}"
        if path is not None:
            message += f"\n\nПодробности: {path}"
        self._log(message)
        try:
            messagebox.showerror("action_recorder", message, parent=self.root)
        except Exception:
            pass


def run_gui(settings: Settings) -> int:
    """Запустить окно и дождаться закрытия."""
    root = tk.Tk()
    Shell(root, settings)
    root.mainloop()
    return 0
