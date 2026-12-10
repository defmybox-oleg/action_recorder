"""Точка входа для сборки exe: без относительных импортов."""

import sys
import traceback
from pathlib import Path


def _log_crash(exc_type, exc, tb):
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        base = (
            Path(sys.executable).parent
            if getattr(sys, "frozen", False)
            else Path(__file__).parent
        )
        (base / "action_recorder_error.txt").write_text(text, encoding="utf-8")
    except Exception:
        pass
    try:
        import tkinter.messagebox as messagebox

        messagebox.showerror(
            "action_recorder",
            f"Ошибка запуска:\n{exc}\n\nПодробности в action_recorder_error.txt",
        )
    except Exception:
        pass


sys.excepthook = _log_crash

from action_recorder.cli import main

if __name__ == "__main__":
    sys.exit(main())
