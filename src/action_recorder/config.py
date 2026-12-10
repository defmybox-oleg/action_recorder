"""Настройки, пути и общие умолчания."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path


def _project_root() -> Path:
    """Корень проекта: папка exe в сборке, корень репозитория при запуске из кода."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _project_root()

# Имена, которые считаются секретными. Сравнение идёт по токенам,
# а не по подстроке: "form_code" не секрет, "smsCode" — секрет.
SECRET_TOKENS = frozenset(
    {
        "password",
        "passwd",
        "passphrase",
        "pwd",
        "pin",
        "secret",
        "token",
        "otp",
        "sms",
        "cvv",
        "cvc",
        "пароль",
        "пин",
        "смс",
    }
)

_TOKEN_RE = re.compile(r"[A-ZА-Я]+(?![a-zа-я])|[A-ZА-Я]?[a-zа-я0-9]+")


@dataclass(frozen=True)
class Settings:
    """Умолчания записи. Меняются флагами CLI, а не редактированием кода."""

    root: Path = PROJECT_ROOT
    settle_quiet_ms: int = 300
    settle_timeout_ms: int = 2_000
    state_quiet_ms: int = 400
    input_merge_ms: int = 1_500
    click_merge_ms: int = 600
    nav_attach_ms: int = 1_500
    screenshot_quality: int = 60
    max_total_mb: int = 200
    max_dom_bytes: int = 2_000_000
    max_table_rows: int = 200
    max_network_events: int = 5000
    dialog_action: str = "accept"
    native_input: bool = True
    desktop_shots: bool = True
    locale: str = "ru-RU"
    timezone: str = "Europe/Moscow"

    @property
    def runtime_dir(self) -> Path:
        return self.root / "runtime"

    @property
    def sessions_dir(self) -> Path:
        return self.runtime_dir / "sessions"

    @property
    def last_session_file(self) -> Path:
        return self.runtime_dir / "last_session.txt"

    @property
    def downloads_dir(self) -> Path:
        return self.runtime_dir / "downloads"

    @property
    def recordings_dir(self) -> Path:
        return self.root / "recordings"

    def ensure_runtime(self) -> None:
        """Создать рабочие каталоги, если их ещё нет."""
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)


def name_tokens(name: str | None) -> set[str]:
    """Разбить имя поля на токены: user_password, smsCode → {user, password}."""
    if not name:
        return set()
    return {token.lower() for token in _TOKEN_RE.findall(name)}


def looks_secret(*names: str | None) -> bool:
    """Похоже ли поле на секретное по имени, id, подписи или autocomplete."""
    for name in names:
        if name and name_tokens(name) & SECRET_TOKENS:
            return True
    return False


def redact_path(path: Path | str) -> str:
    """Заменить домашний каталог пользователя на %USERPROFILE%."""
    text = str(path)
    try:
        home = str(Path.home())
    except RuntimeError:
        return text
    for variant in {home, home.replace("\\", "/")}:
        if text.lower().startswith(variant.lower()):
            return "%USERPROFILE%" + text[len(variant):]
    return text
