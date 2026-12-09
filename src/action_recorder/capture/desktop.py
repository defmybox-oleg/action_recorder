"""Снимки экрана для моментов, которых нет в DOM."""

from __future__ import annotations

from pathlib import Path

_MISSING = None


def pillow_available() -> bool:
    """Установлен ли Pillow: без него снимки экрана просто не делаются."""
    global _MISSING
    if _MISSING is None:
        try:
            import PIL.ImageGrab  # noqa: F401

            _MISSING = False
        except Exception:
            _MISSING = True
    return not _MISSING


def grab_screen(path: Path) -> bool:
    """Снять весь экран в PNG. False, если Pillow недоступен или не вышло."""
    try:
        from PIL import ImageGrab
    except Exception:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        image = ImageGrab.grab(all_screens=True)
        image.save(path, "PNG")
        return True
    except Exception:
        return False
