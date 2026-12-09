"""Клики в системных окнах: координаты, окно, снимок экрана."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .windows import (
    WindowsProbe,
    cursor_position,
    left_button_down,
    screen_size,
    window_from_point,
)


class NativeInputRecorder:
    """Опрашивает мышь в отдельном потоке и пишет клики в native.jsonl.

    Нужен для окон вне браузера: Playwright их не видит, а координаты
    остаются единственным следом действия человека.
    """

    def __init__(self, path: Path, probe: WindowsProbe, interval: float = 0.02) -> None:
        self._path = Path(path)
        self._probe = probe
        self._interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.count = 0

    def start(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._run, name="native-input", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        handle = self._path.open("a", encoding="utf-8", newline="\n")
        previous = False
        try:
            while not self._stop.is_set():
                down = left_button_down()
                if down and not previous:
                    record = self._click()
                    handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
                    handle.write("\n")
                    handle.flush()
                    self.count += 1
                previous = down
                time.sleep(self._interval)
        finally:
            handle.close()

    def _click(self) -> dict:
        point = cursor_position()
        hwnd = window_from_point(point["x"], point["y"])
        info = self._probe.describe(hwnd) if hwnd else None
        relative = None
        if info and info.get("rect"):
            rect = info["rect"]
            relative = {"x": point["x"] - rect["x"], "y": point["y"] - rect["y"]}
        return {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "x": point["x"],
            "y": point["y"],
            "screen": screen_size(),
            "window": info,
            "relative": relative,
        }
