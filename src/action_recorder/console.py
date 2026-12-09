"""Команды управления записью из терминала."""

from __future__ import annotations

from dataclasses import dataclass

# Полные слова и короткие буквы работают одинаково.
ALIASES = {
    "m": "mark",
    "mark": "mark",
    "n": "note",
    "note": "note",
    "p": "pause",
    "pause": "pause",
    "r": "resume",
    "resume": "resume",
    "d": "drop",
    "drop": "drop",
    "b": "begin",
    "begin": "begin",
    "e": "end",
    "end": "end",
    "s": "stop",
    "stop": "stop",
}

HELP = (
    "m — здесь действовал человек\n"
    "n <текст> — комментарий к текущему месту\n"
    "p / r — пауза / продолжить\n"
    "d — отбросить всё записанное до этого места (логин, лишнее)\n"
    "b / e — начало / конец повторяющегося блока\n"
    "s — стоп и упаковка"
)


@dataclass(frozen=True)
class Command:
    """Разобранная команда оператора."""

    name: str
    arg: str = ""


def parse_command(text: str) -> Command | None:
    """Разобрать строку из терминала.

    Пустая строка — None. Неизвестная команда — ValueError.
    """
    stripped = (text or "").strip()
    if not stripped:
        return None
    head, _, tail = stripped.partition(" ")
    name = ALIASES.get(head.lower())
    if name is None:
        raise ValueError(f"неизвестная команда: {head!r}. Введи пустую строку для справки.")
    if name == "note" and not tail.strip():
        raise ValueError("комментарий пустой: нужно n <текст>")
    return Command(name=name, arg=tail.strip() if name == "note" else "")
