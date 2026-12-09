"""Генерация и оценка селекторов по дескриптору элемента.

Чистые функции: на входе словарь, который прислал recorder.js,
на выходе отсортированные кандидаты. Браузер не нужен.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Iterable, Mapping

NON_UNIQUE_PENALTY = 0.30
GENERATED_ID_PENALTY = 0.40
DATA_TEXT_PENALTY = 0.20
MIN_SCORE = 0.05
MAX_SCORE = 0.99

# База для каждого вида селектора — из docs/АРХИТЕКТУРА.md.
SCORE_DATA = 0.95
SCORE_ID = 0.90
SCORE_NAME = 0.85
SCORE_ROLE = 0.85
SCORE_ARIA = 0.80
SCORE_TEXT = 0.60
SCORE_CLASS = 0.45
SCORE_CSS_PATH = 0.35
SCORE_ABSOLUTE_PATH = 0.15

DATA_ATTRS = (
    ("data-testid", SCORE_DATA),
    ("data-qa", SCORE_DATA - 0.01),
    ("data-test", SCORE_DATA - 0.02),
    ("data-action", SCORE_DATA - 0.03),
    ("data-id", SCORE_DATA - 0.05),
    ("data-name", SCORE_DATA - 0.07),
)

TEXT_TAGS = {
    "a",
    "button",
    "label",
    "summary",
    "li",
    "td",
    "th",
    "span",
    "div",
    "h1",
    "h2",
    "h3",
    "h4",
    "p",
}

GENERATED_ID_PREFIXES = (
    "ext-gen",
    "ext-comp",
    "mui-",
    "react-",
    "ember",
    "x-auto",
    "ui-id-",
    "gwt-",
    "yui_",
    "dijit_",
    "j_id",
    "el-id-",
    "__",
)

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)
_HEXISH_RE = re.compile(r"^[0-9a-f]{12,}$", re.IGNORECASE)
_LONG_DIGITS_RE = re.compile(r"\d{5,}")
_LETTER_RE = re.compile(r"[A-Za-zА-Яа-я]")
_IDENT_RE = re.compile(r"^-?[A-Za-z_][A-Za-z0-9_-]*$")
_TAG_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_DATA_TEXT_RE = re.compile(r"^[\d\s.,:;/\-+№%()]+$")
_GENERATED_CLASS_RE = re.compile(
    r"^(?:css|sc|jsx)-[\w-]+$|^[a-z]{1,3}\d{3,}$|^[0-9a-f]{5,}$", re.IGNORECASE
)


@dataclass(frozen=True)
class Candidate:
    """Один вариант селектора с оценкой устойчивости."""

    engine: str
    kind: str
    value: str
    score: float
    matches: int | None = None
    count_key: str | None = None

    @property
    def unique(self) -> bool | None:
        if self.matches is None:
            return None
        return self.matches == 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "kind": self.kind,
            "value": self.value,
            "score": round(self.score, 2),
            "unique": self.unique,
        }


def is_stable_id(value: str | None) -> bool:
    """Похож ли id на заданный человеком, а не сгенерированный фреймворком."""
    if not value or len(value) > 80:
        return False
    if value.lower().startswith(GENERATED_ID_PREFIXES):
        return False
    if _UUID_RE.search(value) or _HEXISH_RE.match(value):
        return False
    if _LONG_DIGITS_RE.search(value):
        return False
    return bool(_LETTER_RE.search(value))


def is_meaningful_class(value: str) -> bool:
    """Стоит ли использовать класс в селекторе."""
    if not value or len(value) > 40:
        return False
    if _GENERATED_CLASS_RE.match(value):
        return False
    return bool(_LETTER_RE.search(value))


def looks_like_data(text: str | None) -> bool:
    """Текст похож на значение, а не на подпись: номер, дата, сумма."""
    value = (text or "").strip()
    if not value:
        return False
    if _DATA_TEXT_RE.match(value):
        return True
    digits = sum(char.isdigit() for char in value)
    return digits / len(value) > 0.5


def _css_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _css_ident(value: str) -> str | None:
    return value if _IDENT_RE.match(value) else None


def _safe_tag(descriptor: Mapping[str, Any]) -> str | None:
    tag = str(descriptor.get("tag") or "").lower()
    return tag if _TAG_RE.match(tag) else None


def _attr_selector(name: str, value: str, tag: str | None = None) -> str:
    prefix = tag or ""
    return f'{prefix}[{name}="{_css_string(value)}"]'


def _step(tag: str, ident: str | None, index: int) -> str:
    safe_tag = tag if _TAG_RE.match(tag) else "div"
    if ident and is_stable_id(ident):
        escaped = _css_ident(ident)
        if escaped:
            return f"#{escaped}"
    return f"{safe_tag}:nth-of-type({max(index, 0) + 1})"


def _data_candidates(descriptor: Mapping[str, Any]) -> Iterable[Candidate]:
    attrs = descriptor.get("attrs") or {}
    for name, score in DATA_ATTRS:
        value = attrs.get(name)
        if value:
            yield Candidate("css", "data", _attr_selector(name, str(value)), score)


def _id_candidate(descriptor: Mapping[str, Any]) -> Iterable[Candidate]:
    ident = descriptor.get("id")
    if not ident:
        return
    escaped = _css_ident(str(ident))
    selector = f"#{escaped}" if escaped else _attr_selector("id", str(ident))
    score = SCORE_ID if is_stable_id(str(ident)) else SCORE_ID - GENERATED_ID_PENALTY
    yield Candidate("css", "id", selector, score)


def _name_candidate(descriptor: Mapping[str, Any]) -> Iterable[Candidate]:
    name = descriptor.get("name")
    if not name:
        return
    yield Candidate(
        "css", "name", _attr_selector("name", str(name), _safe_tag(descriptor)), SCORE_NAME
    )


def _role_candidate(descriptor: Mapping[str, Any]) -> Iterable[Candidate]:
    role = descriptor.get("role")
    name = descriptor.get("accName")
    if not role or not name or '"' in str(name):
        return
    yield Candidate(
        "playwright",
        "role",
        f'role={role}[name="{name}"]',
        SCORE_ROLE,
        count_key=f"{role}|{name}",
    )


def _aria_candidate(descriptor: Mapping[str, Any]) -> Iterable[Candidate]:
    attrs = descriptor.get("attrs") or {}
    label = attrs.get("aria-label")
    if not label:
        return
    yield Candidate(
        "css", "aria", _attr_selector("aria-label", str(label), _safe_tag(descriptor)), SCORE_ARIA
    )


def _text_candidate(descriptor: Mapping[str, Any]) -> Iterable[Candidate]:
    text = str(descriptor.get("text") or "").strip()
    tag = str(descriptor.get("tag") or "").lower()
    if not text or len(text) > 40 or tag not in TEXT_TAGS:
        return
    if '"' in text or "\\" in text:
        return
    score = SCORE_TEXT - (DATA_TEXT_PENALTY if looks_like_data(text) else 0.0)
    yield Candidate("playwright", "text", f'text="{text}"', score, count_key=text)


def _class_candidate(descriptor: Mapping[str, Any]) -> Iterable[Candidate]:
    classes = [str(item) for item in descriptor.get("classes") or []]
    usable = [item for item in classes if is_meaningful_class(item) and _css_ident(item)]
    if not usable:
        return
    selector = (_safe_tag(descriptor) or "") + "".join(f".{item}" for item in usable[:2])
    yield Candidate("css", "class", selector, SCORE_CLASS)


def _self_step(descriptor: Mapping[str, Any]) -> str:
    tag = _safe_tag(descriptor) or "div"
    index = int(descriptor.get("index") or 0)
    return f"{tag}:nth-of-type({max(index, 0) + 1})"


def _css_path_candidates(descriptor: Mapping[str, Any]) -> Iterable[Candidate]:
    ancestors = [item for item in descriptor.get("ancestors") or [] if item.get("tag")]
    if not ancestors:
        return
    absolute_parts = [_step(str(item["tag"]), item.get("id"), int(item.get("n") or 0))
                      for item in reversed(ancestors)]
    absolute_parts.append(_self_step(descriptor))
    yield Candidate("css", "css-path", " > ".join(absolute_parts), SCORE_CSS_PATH - 0.20)

    for depth, ancestor in enumerate(ancestors):
        ident = ancestor.get("id")
        if ident and is_stable_id(str(ident)):
            prefix = _css_ident(str(ident))
            if not prefix:
                continue
            chain = [_step(str(item["tag"]), item.get("id"), int(item.get("n") or 0))
                     for item in reversed(ancestors[:depth])]
            chain.append(_self_step(descriptor))
            selector = f"#{prefix} > " + " > ".join(chain)
            yield Candidate("css", "css-path", selector, SCORE_CSS_PATH)
            return


def _lookup_count(candidate: Candidate, counts: Mapping[str, Any] | None) -> int | None:
    """Сколько раз селектор нашёлся на странице, по данным из JS."""
    if not counts:
        return None
    if candidate.count_key is not None:
        group = counts.get(candidate.kind) or {}
        value = group.get(candidate.count_key)
    else:
        value = (counts.get("css") or {}).get(candidate.value)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def build_selectors(
    descriptor: Mapping[str, Any] | None,
    matches: Mapping[str, int] | None = None,
) -> list[Candidate]:
    """Собрать кандидатов и отсортировать по убыванию устойчивости.

    :param descriptor: словарь элемента из recorder.js. Если в нём есть
        ``counts``, уникальность кандидатов проверяется по ним.
    :param matches: точное число совпадений по строке селектора; сильнее
        данных из дескриптора.
    """
    if not descriptor:
        return []
    counts = descriptor.get("counts")
    if not isinstance(counts, Mapping):
        counts = None
    builders = (
        _data_candidates,
        _id_candidate,
        _name_candidate,
        _role_candidate,
        _aria_candidate,
        _text_candidate,
        _class_candidate,
        _css_path_candidates,
    )
    collected: dict[str, Candidate] = {}
    for builder in builders:
        for candidate in builder(descriptor):
            previous = collected.get(candidate.value)
            if previous is None or candidate.score > previous.score:
                collected[candidate.value] = candidate

    result: list[Candidate] = []
    for candidate in collected.values():
        count = matches.get(candidate.value) if matches is not None else None
        if count is None:
            count = _lookup_count(candidate, counts)
        if count == 0:
            continue
        score = candidate.score
        if count is not None and count != 1:
            score -= NON_UNIQUE_PENALTY
        score = max(MIN_SCORE, min(MAX_SCORE, score))
        result.append(replace(candidate, score=round(score, 2), matches=count))
    result.sort(key=lambda item: (-item.score, item.kind, item.value))
    return result


def describe_target(candidates: list[Candidate], limit: int = 3) -> dict[str, Any]:
    """Собрать блок target для scenario.json: основной селектор и запасные."""
    if not candidates:
        return {"selector": None, "fallbacks": [], "selectors": []}
    best = candidates[0].value
    fallbacks: list[str] = []
    for candidate in candidates[1:]:
        if candidate.value != best and candidate.value not in fallbacks:
            fallbacks.append(candidate.value)
        if len(fallbacks) >= limit:
            break
    return {
        "selector": best,
        "fallbacks": fallbacks,
        "selectors": [candidate.to_dict() for candidate in candidates],
    }
