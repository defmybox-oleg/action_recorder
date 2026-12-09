"""Нормализация сырых событий в шаги сценария."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import Settings

ACTION_WITH_NAVIGATION = {"click", "dblclick", "fill", "press", "select", "change"}
CHECKBOX_TYPES = {"checkbox", "radio"}
FILE_TYPE = "file"


@dataclass
class Step:
    """Один шаг сценария: одно осмысленное действие человека."""

    action: str
    first_seq: int
    last_seq: int
    t_ms: float
    ts: str = ""
    page: str = ""
    frame: dict[str, Any] = field(default_factory=dict)
    target: dict[str, Any] | None = None
    input: dict[str, Any] | None = None
    key: tuple | None = None
    human: bool = False
    note: str = ""
    manual_reason: str = ""
    noise: bool = False
    caused_navigation: bool = False
    opens_page: bool = False
    submitted: bool = False
    url: str = ""
    state_before: int | None = None
    state_after: int | None = None


def element_key(descriptor: dict[str, Any] | None) -> tuple | None:
    """Ключ элемента для склейки событий в один шаг."""
    if not descriptor:
        return None
    ident = descriptor.get("id")
    if ident:
        return ("id", str(ident))
    name = descriptor.get("name")
    if name:
        return ("name", str(name))
    acc = descriptor.get("accName")
    if acc:
        return ("acc", descriptor.get("tag"), str(acc))
    return ("pos", descriptor.get("tag"), descriptor.get("index"))


def _control(event: dict[str, Any]) -> dict[str, Any] | None:
    data = event.get("data") or {}
    return data.get("control") or data.get("target")


def _target(event: dict[str, Any]) -> dict[str, Any] | None:
    data = event.get("data") or {}
    return data.get("target") or data.get("control")


def _step(event: dict[str, Any], action: str, **kwargs: Any) -> Step:
    data = event.get("data") or {}
    return Step(
        action=action,
        first_seq=int(event.get("seq") or 0),
        last_seq=int(event.get("seq") or 0),
        t_ms=float(event.get("t_ms") or 0.0),
        ts=str(event.get("ts") or ""),
        page=str(event.get("page") or ""),
        frame=dict(event.get("frame") or {}),
        url=str(event.get("url") or ""),
        **kwargs,
    )


def _identity(step: Step) -> tuple | None:
    if step.key is not None:
        return step.key
    return element_key(step.target)


def _frame_key(step: Step) -> str:
    frame = step.frame or {}
    return f"{frame.get('depth', 0)}:{frame.get('index', 0)}:{frame.get('url', '')}"


def _same_element(left: Step, right: Step) -> bool:
    return _identity(left) is not None and _identity(left) == _identity(right)


def _is_change_of(step: Step, descriptor: dict[str, Any] | None) -> bool:
    if descriptor is None:
        return False
    tag = str(descriptor.get("tag") or "").lower()
    kind = str(descriptor.get("type") or "").lower()
    return tag == "select" or kind in CHECKBOX_TYPES or kind == FILE_TYPE


def build_steps(
    events: list[dict[str, Any]],
    settings: Settings,
) -> tuple[list[Step], dict[str, Any]]:
    """Собрать шаги из actions.jsonl.

    Возвращает шаги и служебные метки: точку отсечения и границы блока.
    """
    steps: list[Step] = []
    info: dict[str, Any] = {"started_from_seq": None, "block": None}
    pending_note = ""
    pause_started: dict[str, Any] | None = None
    block_start: int | None = None
    seen_page = False
    seen_navigation = False

    for event in events:
        kind = str(event.get("kind") or "")
        seq = int(event.get("seq") or 0)
        data = event.get("data") or {}

        if kind == "mark":
            mark = str(data.get("mark") or "")
            note = str(data.get("note") or "")
            if mark == "drop":
                steps.clear()
                pending_note = ""
                info["started_from_seq"] = seq
            elif mark == "human":
                if steps:
                    steps[-1].human = True
                    if note:
                        steps[-1].note = note
                else:
                    steps.append(_manual(event, "user_marked", note))
            elif mark == "note":
                if steps:
                    steps[-1].note = note
                else:
                    pending_note = note
            elif mark == "pause_start":
                pause_started = event
            elif mark == "pause_end":
                step = _manual(event, "user_paused", "")
                if pause_started is not None:
                    step.input = {
                        "duration_ms": round(
                            float(event.get("t_ms") or 0) - float(pause_started.get("t_ms") or 0)
                        )
                    }
                steps.append(step)
                pause_started = None
            elif mark == "block_begin":
                block_start = seq
            elif mark == "block_end" and block_start is not None:
                info["block"] = (block_start, seq)
                block_start = None
            continue

        if kind == "page_open":
            if not seen_page:
                seen_page = True
                continue
            if steps:
                steps[-1].opens_page = True
                steps[-1].last_seq = seq
            else:
                steps.append(
                    _step(event, "new_tab", input={"url": str(data.get("url") or "")})
                )
            continue

        if kind == "page_close":
            continue

        if kind == "navigate":
            if not seen_navigation and not steps:
                # Первая навигация до любых действий — открытие стартовой
                # страницы, а не действие человека.
                seen_navigation = True
                continue
            seen_navigation = True
            previous = steps[-1] if steps else None
            gap = float(event.get("t_ms") or 0) - previous.t_ms if previous else 1e9
            if previous is not None and gap <= settings.nav_attach_ms and (
                previous.action in ACTION_WITH_NAVIGATION or previous.opens_page
            ):
                previous.caused_navigation = True
                previous.last_seq = seq
            else:
                steps.append(
                    _step(
                        event,
                        "navigate",
                        input={"url": str(event.get("url") or data.get("url") or "")},
                    )
                )
            continue

        if kind == "submit":
            if steps:
                steps[-1].submitted = True
                steps[-1].last_seq = seq
            continue

        if kind in {"click", "dblclick"}:
            if kind == "dblclick":
                template = _step(event, "click", target=_target(event))
                removed = 0
                while (
                    removed < 2
                    and steps
                    and steps[-1].action == "click"
                    and _same_element(steps[-1], template)
                    and event.get("t_ms", 0) - steps[-1].t_ms <= settings.click_merge_ms * 2
                ):
                    steps.pop()
                    removed += 1
            steps.append(
                _step(
                    event,
                    kind,
                    target=_target(event),
                    input={"button": data.get("button"), "clicks": data.get("clicks")},
                )
            )
            continue

        if kind == "input":
            descriptor = _target(event)
            new_fill = _step(event, "fill", target=descriptor)
            new_fill.key = element_key(descriptor)
            new_fill.input = {
                "text": descriptor.get("value") if descriptor else None,
                "masked": bool(descriptor.get("secret")) if descriptor else False,
                "length": descriptor.get("valueLength") if descriptor else 0,
            }
            previous = steps[-1] if steps else None
            merge = (
                previous is not None
                and previous.action == "fill"
                and _same_element(previous, new_fill)
                and _frame_key(previous) == _frame_key(new_fill)
                and new_fill.t_ms - previous.t_ms <= settings.input_merge_ms
            )
            if merge:
                previous.last_seq = new_fill.last_seq
                previous.t_ms = new_fill.t_ms
                previous.input = new_fill.input
                previous.target = new_fill.target
            else:
                steps.append(new_fill)
            continue

        if kind == "change":
            descriptor = _control(event)
            kind_of_field = str((descriptor or {}).get("type") or "").lower()
            tag = str((descriptor or {}).get("tag") or "").lower()
            if tag == "select":
                action = "select"
                payload = {"selected": (descriptor or {}).get("selectedText")}
            elif kind_of_field in CHECKBOX_TYPES:
                checked = bool((descriptor or {}).get("checked"))
                action = "check" if checked else "uncheck"
                payload = {"checked": checked}
            elif kind_of_field == FILE_TYPE:
                action = "upload"
                payload = {"files": data.get("files") or []}
            else:
                action = "change"
                payload = {}
            new_step = _step(event, action, target=descriptor, input=payload)
            new_step.key = element_key(descriptor)
            previous = steps[-1] if steps else None
            if (
                previous is not None
                and previous.action == "click"
                and _is_change_of(previous, descriptor)
                and _same_element(previous, new_step)
                and new_step.t_ms - previous.t_ms <= 2000
            ):
                steps.pop()
            steps.append(new_step)
            continue

        if kind == "key":
            control = data.get("control")
            modifiers = [
                name
                for name, active in (
                    ("Ctrl", data.get("ctrl")),
                    ("Alt", data.get("alt")),
                    ("Shift", data.get("shift")),
                    ("Meta", data.get("meta")),
                )
                if active
            ]
            step = _step(
                event,
                "press",
                target=control,
                input={
                    "key": str(data.get("key") or ""),
                    "modifiers": modifiers,
                    "editable": bool(data.get("editable")),
                },
            )
            step.key = element_key(control)
            steps.append(step)
            continue

        if kind == "scroll":
            descriptor = data.get("target")
            new_scroll = _step(
                event,
                "scroll",
                target=descriptor,
                input={"x": data.get("x"), "y": data.get("y"), "doc": data.get("doc")},
            )
            new_scroll.noise = True
            previous = steps[-1] if steps else None
            if (
                previous is not None
                and previous.action == "scroll"
                and new_scroll.t_ms - previous.t_ms <= 1000
            ):
                previous.last_seq = new_scroll.last_seq
                previous.t_ms = new_scroll.t_ms
                previous.input = new_scroll.input
            else:
                steps.append(new_scroll)
            continue

        if kind == "dialog":
            steps.append(
                _step(
                    event,
                    "dialog",
                    input={
                        "type": data.get("type"),
                        "message": data.get("message"),
                        "action": data.get("action"),
                    },
                )
            )
            continue

        if kind == "download":
            steps.append(
                _step(
                    event,
                    "download",
                    input={
                        "name": data.get("name"),
                        "file": data.get("file"),
                        "size": data.get("size"),
                        "url": data.get("url"),
                    },
                )
            )
            continue

    if pause_started is not None:
        steps.append(_manual(pause_started, "user_paused", ""))

    if pending_note and steps:
        steps[-1].note = pending_note

    return steps, info


def _manual(event: dict[str, Any], reason: str, note: str) -> Step:
    return Step(
        action="manual_wait",
        first_seq=int(event.get("seq") or 0),
        last_seq=int(event.get("seq") or 0),
        t_ms=float(event.get("t_ms") or 0.0),
        ts=str(event.get("ts") or ""),
        page=str(event.get("page") or ""),
        frame=dict(event.get("frame") or {}),
        manual_reason=reason,
        note=note,
        human=True,
    )
