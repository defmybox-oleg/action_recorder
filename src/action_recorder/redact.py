"""Очистка чувствительных данных в строках и именах файлов."""

from __future__ import annotations

import re

_QUERY_SECRET_RE = re.compile(
    r"(?i)\b(token|session|sessionid|auth|password|passwd|pwd|pin|secret|sid)=([^&#]*)"
)
_TEXT_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|pin|token|secret|otp|sms|cvv|cvc)\b\s*[=:]\s*(\S+)"
)
_BAD_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def redact_url(url: str | None, limit: int = 1000) -> str:
    """Убрать фрагмент и значения секретных параметров из адреса."""
    text = str(url or "").split("#", 1)[0]
    text = _QUERY_SECRET_RE.sub(lambda match: f"{match.group(1)}=***", text)
    if len(text) > limit:
        text = text[:limit] + "…"
    return text


def redact_text(text: str | None, limit: int = 2000) -> str:
    """Замазать значения, похожие на секреты, в свободном тексте."""
    value = str(text or "")
    value = _TEXT_SECRET_RE.sub(lambda match: f"{match.group(1)}=***", value)
    if len(value) > limit:
        value = value[:limit] + "…"
    return value


def sanitize_filename(name: str | None, fallback: str = "file") -> str:
    """Сделать из предложенного браузером имени безопасное имя файла."""
    base = str(name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = _BAD_FILENAME_RE.sub("_", base).strip(" .")
    if not base:
        return fallback
    return base[:100]
