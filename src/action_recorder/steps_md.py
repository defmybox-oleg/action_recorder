"""Человеческая инструкция steps.md."""

from __future__ import annotations

from typing import Any

REASON_TEXT = {
    "user_marked": "отмечено оператором",
    "user_paused": "пауза в записи",
    "inactivity_after_click": "долгая пауза после действия",
    "native_window_suspected": "системное окно вне браузера",
}


def target_name(target: dict[str, Any] | None) -> str:
    """Как назвать элемент в инструкции."""
    if not target:
        return "элемент"
    for key in ("accName", "text", "label", "placeholder", "name"):
        value = target.get(key)
        if value:
            text = " ".join(str(value).split())
            return text[:80]
    selector = target.get("selector")
    return str(selector)[:80] if selector else "элемент"


def _short(value: Any, limit: int = 120) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit] + ("…" if len(text) > limit else "")


def describe_step(step: dict[str, Any]) -> str:
    """Одна строка инструкции для шага."""
    action = str(step.get("action") or "")
    target = step.get("target") or {}
    payload = step.get("input") or {}
    name = target_name(target)

    if action == "click":
        text = f"Нажать «{name}»"
    elif action == "dblclick":
        text = f"Дважды нажать «{name}»"
    elif action == "fill":
        if payload.get("masked"):
            text = f"Ввести секретное значение (скрыто) в поле «{name}»"
        else:
            text = f"Ввести «{_short(payload.get('text'))}» в поле «{name}»"
    elif action == "select":
        text = f"Выбрать «{_short(payload.get('selected'))}» в списке «{name}»"
    elif action == "check":
        text = f"Поставить галочку «{name}»"
    elif action == "uncheck":
        text = f"Снять галочку «{name}»"
    elif action == "upload":
        files = ", ".join(str(item.get("name")) for item in payload.get("files") or [])
        text = f"Загрузить файл «{_short(files, 60)}» через «{name}»"
    elif action == "press":
        keys = "+".join([*(payload.get("modifiers") or []), str(payload.get("key") or "")])
        where = f" в поле «{name}»" if payload.get("editable") else ""
        text = f"Нажать {keys}{where}"
    elif action == "navigate":
        text = f"Открыть {_short(payload.get('url'), 200)}"
    elif action == "new_tab":
        text = "Открыть новую вкладку"
    elif action == "dialog":
        verb = "Отклонить" if payload.get("action") == "dismiss" else "Подтвердить"
        text = f"{verb} сообщение «{_short(payload.get('message'))}»"
    elif action == "download":
        text = f"Скачать файл «{_short(payload.get('name'), 80)}»"
    elif action == "manual_wait":
        reason = REASON_TEXT.get(str(step.get("manual_reason") or ""), "действие человека")
        text = f"⏸ Человек: {reason}"
        duration = payload.get("duration_ms")
        if duration:
            text += f" ({round(float(duration) / 1000, 1)} с)"
    elif action == "scroll":
        text = "Прокрутить страницу"
    else:
        text = f"Действие: {action}"

    note = step.get("note")
    if note:
        text += f" — {_short(note)}"
    if step.get("human") and action != "manual_wait":
        text += " — здесь действует человек"
    wait = step.get("wait_for") or {}
    if wait.get("text") and action != "manual_wait":
        text += f"; ожидание: {wait['text']}"
    return text


def render_steps(scenario: dict[str, Any]) -> str:
    """Собрать steps.md из сценария."""
    steps = scenario.get("steps") or []
    visible = [step for step in steps if not step.get("noise")]
    lines: list[str] = []
    name = scenario.get("name") or "Сценарий"
    lines.append(f"# {name}")
    lines.append("")
    if scenario.get("comment"):
        lines.append(str(scenario["comment"]))
        lines.append("")
    lines.append(f"Создано: {scenario.get('created_at') or '—'}")
    params = scenario.get("params") or {}
    if params:
        pairs = ", ".join(f"{key}={value}" for key, value in params.items())
        lines.append(f"Параметры: {pairs}")
    lines.append("")
    lines.append("## Шаги")
    lines.append("")
    for index, step in enumerate(visible, start=1):
        mark = "" if step.get("human") else ""
        prefix = "⏸ " if step.get("human") and step.get("action") != "manual_wait" else ""
        lines.append(f"{index}. {prefix}{describe_step(step)}{mark}")
    lines.append("")

    noise = len(steps) - len(visible)
    if noise:
        lines.append(f"Прокруток и служебных шагов в записи: {noise} (в инструкцию не выведены).")
        lines.append("")

    repeat = scenario.get("suggested_repeat") or {}
    if repeat.get("from"):
        lines.append(
            f"Повторяющийся блок: шаги {repeat['from']}–{repeat.get('to')} "
            f"({repeat.get('why') or 'отмечен оператором'})."
        )
    else:
        lines.append(
            "Границы повторяющегося блока не отмечены. Если эти действия повторяются "
            "для каждой формы, укажите их при записи командами b и e."
        )
    lines.append("")
    return "\n".join(lines)
