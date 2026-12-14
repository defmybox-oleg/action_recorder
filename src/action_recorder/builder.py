"""Сборка scenario.json и steps.md из каталога сессии."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import Settings
from .normalize import Step, build_steps
from .selectors import build_selectors, describe_target
from .steps_md import render_steps

TARGET_FIELDS = (
    "tag",
    "type",
    "id",
    "name",
    "role",
    "accName",
    "label",
    "placeholder",
    "text",
    "attrs",
    "bbox",
    "index",
    "visible",
    "enabled",
    "checked",
    "secret",
    "value",
    "valueLength",
    "selectedText",
)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            records.append(item)
    return records


def load_states(session_dir: Path) -> dict[int, dict[str, Any]]:
    states: dict[int, dict[str, Any]] = {}
    folder = session_dir / "states"
    if not folder.is_dir():
        return states
    for path in sorted(folder.glob("*.json")):
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        states[int(meta.get("id") or 0)] = meta
    return states


def build_session(session_dir: Path, settings: Settings | None = None) -> dict[str, Any]:
    """Собрать сценарий и инструкцию, записать их в каталог сессии."""
    settings = settings or Settings()
    session_dir = Path(session_dir)
    events = read_jsonl(session_dir / "actions.jsonl")
    timeline = read_jsonl(session_dir / "timeline.jsonl")
    states = load_states(session_dir)
    windows = _windows_by_state(read_jsonl(session_dir / "windows.jsonl"))
    texts = _state_texts(session_dir, states)
    session_meta = _session_meta(session_dir)

    steps, info = build_steps(events, settings)
    _drop_start_navigation(steps, session_meta.get("start_url"))
    _attach_states(steps, timeline)

    step_dicts: list[dict[str, Any]] = []
    previous_t: float | None = None
    for index, step in enumerate(steps, start=1):
        manual = step.action == "manual_wait"
        before = None if manual else states.get(step.state_before or 0)
        after = None if manual else states.get(step.state_after or 0)
        target = _target_block(step.target)
        dialogs = [] if manual else _new_dialogs(windows, step.state_before, step.state_after)
        wait = _derive_wait(step, before, after, texts)
        hints = _hints(step, before, after)
        if dialogs:
            step.human = True
            for window in dialogs:
                hints.append(f"системное окно: {window.get('title') or window.get('class')}")
            if wait is None:
                wait = {"kind": "window_closed", "text": "системное окно закрылось"}
        timings: dict[str, float] = {}
        if after and after.get("t_ms") is not None:
            timings["action_to_state_ms"] = round(float(after["t_ms"]) - step.t_ms, 1)

        payload: dict[str, Any] = {
            "n": index,
            "action": step.action,
            "human": step.human,
            "ts": step.ts,
            "since_prev_ms": (
                round(step.t_ms - previous_t, 1) if previous_t is not None else None
            ),
            "page": {"id": step.page},
            "frame": {
                "index": step.frame.get("index", 0),
                "depth": step.frame.get("depth", 0),
                "name": step.frame.get("name"),
                "url": step.frame.get("url"),
                "path": step.frame.get("path") or [],
            },
            "target": target,
            "input": step.input,
            "before": _state_block(before, None if manual else step.state_before),
            "after": _state_block(after, None if manual else step.state_after),
            "timings": timings or None,
            "wait_for": wait,
            "hints": hints or None,
        }
        if step.note:
            payload["note"] = step.note
        if step.manual_reason:
            payload["manual_reason"] = step.manual_reason
        if step.noise:
            payload["noise"] = True
        if step.caused_navigation:
            payload["caused_navigation"] = True
        if step.opens_page:
            payload["opens_page"] = True
        if step.submitted:
            payload["submitted"] = True
        step_dicts.append(payload)
        previous_t = step.t_ms

    scenario: dict[str, Any] = {
        "schema_version": 1,
        "name": session_meta.get("name"),
        "comment": session_meta.get("comment"),
        "created_at": session_meta.get("started_at"),
        "started_from": (
            {"seq": info["started_from_seq"]} if info.get("started_from_seq") else None
        ),
        "params": session_meta.get("params") or {},
        "suggested_repeat": _repeat(info, steps),
        "environment": {"ref": "run.json"},
        "steps": step_dicts,
    }

    (session_dir / "scenario.json").write_text(
        json.dumps(scenario, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (session_dir / "steps.md").write_text(render_steps(scenario), encoding="utf-8")
    return scenario


def _session_meta(session_dir: Path) -> dict[str, Any]:
    path = session_dir / "session.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _windows_by_state(records: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    result: dict[int, list[dict[str, Any]]] = {}
    for item in records:
        state = int(item.get("state") or 0)
        result[state] = list(item.get("windows") or [])
    return result


def _state_texts(
    session_dir: Path, states: dict[int, dict[str, Any]]
) -> dict[int, str]:
    texts: dict[int, str] = {}
    for state_id, meta in states.items():
        text_meta = meta.get("text") or {}
        relative = text_meta.get("file")
        if not relative:
            continue
        path = session_dir / relative
        try:
            texts[state_id] = path.read_text(encoding="utf-8")[:200_000]
        except OSError:
            continue
    return texts


def _drop_start_navigation(steps: list[Step], start_url: str | None) -> None:
    """Открытие стартового адреса — не действие человека."""
    if not start_url or not steps:
        return
    first = steps[0]
    if first.action != "navigate":
        return
    url = (first.input or {}).get("url")
    if url and str(url) == str(start_url):
        steps.pop(0)


def _attach_states(steps: list[Step], timeline: list[dict[str, Any]]) -> None:
    ranges: list[tuple[int, int, int]] = []
    for item in timeline:
        if "state" not in item:
            continue
        ranges.append(
            (
                int(item.get("seq_from") or 0),
                int(item.get("seq_to") or 0),
                int(item.get("state") or 0),
            )
        )
    if not ranges:
        return
    max_state = max(rng[2] for rng in ranges)
    for step in steps:
        after: int | None = None
        for seq_from, seq_to, state in ranges:
            if seq_from <= step.last_seq <= seq_to:
                after = state
                break
        if after is None:
            later = [state for seq_from, seq_to, state in ranges if seq_to >= step.last_seq]
            after = min(later) if later else max_state
        step.state_after = after
        step.state_before = after - 1 if after > 0 else 0


def _target_block(descriptor: dict[str, Any] | None) -> dict[str, Any] | None:
    if not descriptor:
        return None
    candidates = build_selectors(descriptor)
    described = describe_target(candidates)
    result: dict[str, Any] = {
        key: descriptor[key] for key in TARGET_FIELDS if descriptor.get(key) is not None
    }
    result.update(described)
    return result


def _state_block(meta: dict[str, Any] | None, state_id: int | None) -> dict[str, Any] | None:
    if meta is None:
        return {"state": state_id} if state_id is not None else None
    return {
        "state": meta.get("id"),
        "url": meta.get("url"),
        "screenshot": meta.get("screenshot"),
        "dom": (meta.get("dom") or {}).get("hash"),
        "text_chars": (meta.get("text") or {}).get("chars"),
        "table_rows": (meta.get("tables") or {}).get("rows"),
    }


def _new_dialogs(
    windows: dict[int, list[dict[str, Any]]], before: int | None, after: int | None
) -> list[dict[str, Any]]:
    if before is None or after is None:
        return []
    previous = {window.get("hwnd") for window in windows.get(before, [])}
    return [
        window
        for window in windows.get(after, [])
        if window.get("hwnd") not in previous
    ]


def _new_line(
    before: str | None, after: str | None, limit: int = 120
) -> str | None:
    if not before or not after or before == after:
        return None
    old = set(before.splitlines())
    for line in after.splitlines():
        text = line.strip()
        if text and text not in old and len(text) >= 3:
            return text[:limit]
    return None


def _derive_wait(
    step: Step,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    texts: dict[int, str],
) -> dict[str, Any] | None:
    if step.action == "dialog":
        return {"kind": "window_closed", "text": "диалог браузера закрыт"}
    if step.action == "manual_wait":
        return {"kind": "user", "text": "действие человека"}
    if before is None or after is None:
        return None
    if before.get("url") != after.get("url"):
        return {"kind": "url", "value": after.get("url"), "text": "адрес изменился"}
    rows_before = (before.get("tables") or {}).get("rows")
    rows_after = (after.get("tables") or {}).get("rows")
    if rows_after is not None and rows_before != rows_after:
        return {
            "kind": "table_rows",
            "value": rows_after,
            "text": f"строк в таблице: {rows_after}",
        }
    new_line = _new_line(
        texts.get(int(before.get("id") or 0)), texts.get(int(after.get("id") or 0))
    )
    if new_line:
        return {
            "kind": "text",
            "value": new_line,
            "text": f"появился текст «{new_line}»",
        }
    if (before.get("dom") or {}).get("hash") != (after.get("dom") or {}).get("hash"):
        return {"kind": "dom", "text": "DOM изменился"}
    return None


def _hints(
    step: Step,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> list[str]:
    hints: list[str] = []
    if before is not None and after is not None:
        if before.get("url") == after.get("url"):
            hints.append("адрес не изменился")
        if (before.get("dom") or {}).get("hash") == (after.get("dom") or {}).get("hash"):
            hints.append("DOM не изменился")
    if after is not None:
        if after.get("race"):
            hints.append("снимок состояния мог быть снят с запозданием")
        if after.get("error"):
            hints.append(f"ошибка снимка: {str(after['error'])[:80]}")
    if step.action == "fill" and (step.target or {}).get("secret"):
        hints.append("значение поля скрыто")
    if step.action == "scroll":
        hints.append("прокрутка: в инструкцию не выводится")
    return hints


def _repeat(info: dict[str, Any], steps: list[Step]) -> dict[str, Any] | None:
    block = info.get("block")
    if not block:
        return None
    start, end = block
    indexes = [
        index
        for index, step in enumerate(steps, start=1)
        if start <= step.first_seq and step.last_seq <= end
    ]
    if not indexes:
        return None
    return {
        "from": min(indexes),
        "to": max(indexes),
        "confidence": "marked",
        "why": "оператор отметил границы b/e",
    }
