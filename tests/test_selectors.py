"""Тесты генерации селекторов на синтетических дескрипторах."""

import unittest

from action_recorder.selectors import (
    build_selectors,
    describe_target,
    is_meaningful_class,
    is_stable_id,
    looks_like_data,
)


def descriptor(**overrides):
    """Дескриптор кнопки «Подписать» с разумными умолчаниями."""
    base = {
        "tag": "button",
        "type": "button",
        "id": None,
        "name": None,
        "classes": [],
        "role": "button",
        "accName": "Подписать",
        "label": None,
        "placeholder": None,
        "text": "Подписать",
        "attrs": {},
        "bbox": [10, 20, 90, 24],
        "index": 0,
        "visible": True,
        "enabled": True,
        "checked": None,
        "secret": False,
        "value": None,
        "valueLength": 0,
        "selectedText": None,
        "ancestors": [],
    }
    base.update(overrides)
    return base


def values(candidates):
    return [candidate.value for candidate in candidates]


def by_kind(candidates, kind):
    return [candidate for candidate in candidates if candidate.kind == kind]


class StableIdTest(unittest.TestCase):
    def test_human_ids(self):
        for value in ("form0_sign", "sign", "btn-submit", "allActionsОсновнаяКоманднаяПанель"):
            self.assertTrue(is_stable_id(value), value)

    def test_generated_ids(self):
        for value in (
            "ext-gen1234",
            "mui-1234567",
            "id_1640000000000",
            "a1b2c3d4e5f6a7b8",
            "12345",
            "3f2504e0-4f89-11d3-9a0c-0305e82c3301",
            "",
            None,
        ):
            self.assertFalse(is_stable_id(value), value)


class MeaningfulClassTest(unittest.TestCase):
    def test_framework_classes(self):
        self.assertFalse(is_meaningful_class("css-1x2y3z"))
        self.assertFalse(is_meaningful_class("sc-bdVaJa"))
        self.assertFalse(is_meaningful_class("a1b2c3"))

    def test_human_classes(self):
        self.assertTrue(is_meaningful_class("sign-button"))
        self.assertTrue(is_meaningful_class("x-btn-inner"))


class LooksLikeDataTest(unittest.TestCase):
    def test_numbers_and_dates(self):
        for text in ("0503164", "01.12.2026", "1 234,56", "№ 15"):
            self.assertTrue(looks_like_data(text), text)

    def test_labels(self):
        for text in ("Подписать", "Экономист", "Еще", "Найти..."):
            self.assertFalse(looks_like_data(text), text)


class BuildSelectorsTest(unittest.TestCase):
    def test_data_testid_wins(self):
        candidates = build_selectors(
            descriptor(attrs={"data-testid": "sign"}, id="form0_sign")
        )
        self.assertEqual(candidates[0].value, '[data-testid="sign"]')
        self.assertEqual(candidates[0].score, 0.95)

    def test_stable_id(self):
        candidates = build_selectors(descriptor(id="form0_sign", role=None, text=""))
        self.assertEqual(candidates[0].value, "#form0_sign")
        self.assertEqual(candidates[0].score, 0.9)

    def test_generated_id_is_penalized(self):
        candidates = build_selectors(descriptor(id="ext-gen1234", attrs={}))
        ident = by_kind(candidates, "id")[0]
        self.assertEqual(ident.score, 0.5)
        self.assertNotEqual(candidates[0].kind, "id")

    def test_role_with_accessible_name(self):
        candidates = build_selectors(descriptor())
        role = by_kind(candidates, "role")[0]
        self.assertEqual(role.value, 'role=button[name="Подписать"]')
        self.assertEqual(role.engine, "playwright")

    def test_name_is_tag_scoped(self):
        candidates = build_selectors(
            descriptor(tag="input", type="text", name="form_number", role="textbox", text="",
                       accName="Номер формы")
        )
        name = by_kind(candidates, "name")[0]
        self.assertEqual(name.value, 'input[name="form_number"]')

    def test_text_candidate(self):
        candidates = build_selectors(descriptor(id=None, role=None, name=None))
        self.assertIn('text="Подписать"', values(candidates))

    def test_numeric_text_is_penalized(self):
        candidates = build_selectors(
            descriptor(id="0503164", text="0503164", role=None, name=None)
        )
        text = by_kind(candidates, "text")[0]
        self.assertLessEqual(text.score, 0.41)

    def test_quotes_do_not_break_selectors(self):
        candidates = build_selectors(
            descriptor(accName='Он сказал "да"', text='Он сказал "да"')
        )
        self.assertFalse(any('name="Он сказал "да""' in value for value in values(candidates)))
        self.assertFalse(any(value.startswith("text=") for value in values(candidates)))

    def test_attribute_quotes_are_escaped(self):
        candidates = build_selectors(descriptor(name='a"b', attrs={}))
        name = by_kind(candidates, "name")[0]
        self.assertEqual(name.value, 'button[name="a\\"b"]')

    def test_non_unique_penalty(self):
        candidates = build_selectors(
            descriptor(id="form0_sign", role=None, text=""),
            matches={"#form0_sign": 3},
        )
        ident = by_kind(candidates, "id")[0]
        self.assertEqual(ident.score, 0.6)
        self.assertFalse(ident.unique)

    def test_missing_selector_is_dropped(self):
        candidates = build_selectors(
            descriptor(id="form0_sign"),
            matches={"#form0_sign": 0},
        )
        self.assertNotIn("#form0_sign", values(candidates))

    def test_unique_flag_without_verification(self):
        candidates = build_selectors(descriptor(id="form0_sign"))
        self.assertIsNone(candidates[0].unique)

    def test_css_path_uses_stable_ancestor(self):
        ancestors = [
            {"tag": "td", "id": None, "cls": [], "n": 1},
            {"tag": "tr", "id": None, "cls": [], "n": 0},
            {"tag": "tbody", "id": None, "cls": [], "n": 0},
            {"tag": "table", "id": "grid", "cls": [], "n": 0},
        ]
        candidates = build_selectors(
            descriptor(id=None, role=None, name=None, text="", ancestors=ancestors, index=0)
        )
        path = by_kind(candidates, "css-path")[0]
        self.assertTrue(path.value.startswith("#grid > "), path.value)
        self.assertIn("tbody:nth-of-type(1)", path.value)
        self.assertIn("td:nth-of-type(2)", path.value)
        self.assertTrue(path.value.endswith("button:nth-of-type(1)"))

    def test_absolute_css_path_is_last_resort(self):
        ancestors = [{"tag": "div", "id": None, "cls": [], "n": 4}]
        candidates = build_selectors(
            descriptor(id=None, role=None, name=None, text="", ancestors=ancestors)
        )
        path = by_kind(candidates, "css-path")[0]
        self.assertEqual(path.score, 0.15)
        self.assertIn("div:nth-of-type(5)", path.value)

    def test_candidates_are_sorted(self):
        candidates = build_selectors(
            descriptor(id="form0_sign", attrs={"data-testid": "sign"})
        )
        scores = [candidate.score for candidate in candidates]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_empty_descriptor(self):
        self.assertEqual(build_selectors(None), [])
        self.assertEqual(build_selectors({}), [])

    def test_duplicate_values_are_merged(self):
        candidates = build_selectors(
            descriptor(
                id="form0_sign",
                name="sign",
                attrs={"data-testid": "sign", "aria-label": "Подписать"},
            )
        )
        found = values(candidates)
        self.assertEqual(len(found), len(set(found)))

    def test_counts_mark_text_as_non_unique(self):
        candidates = build_selectors(
            descriptor(
                role="button",
                accName="Подписать",
                text="Подписать",
                counts={
                    "css": {},
                    "text": {"Подписать": 2},
                    "role": {"button|Подписать": 2},
                },
            )
        )
        text = by_kind(candidates, "text")[0]
        role = by_kind(candidates, "role")[0]
        self.assertEqual(text.score, 0.3)
        self.assertFalse(text.unique)
        self.assertEqual(role.score, 0.55)
        self.assertFalse(role.unique)

    def test_counts_confirm_unique_id(self):
        candidates = build_selectors(
            descriptor(id="form0_sign", role=None, text="", counts={"css": {"#form0_sign": 1}})
        )
        ident = by_kind(candidates, "id")[0]
        self.assertTrue(ident.unique)
        self.assertEqual(ident.score, 0.9)

    def test_zero_count_drops_candidate(self):
        candidates = build_selectors(
            descriptor(id="form0_sign", counts={"css": {"#form0_sign": 0}})
        )
        self.assertNotIn("#form0_sign", values(candidates))


class DescribeTargetTest(unittest.TestCase):
    def test_best_and_fallbacks(self):
        candidates = build_selectors(
            descriptor(id="form0_sign", attrs={"data-testid": "sign"})
        )
        target = describe_target(candidates)
        self.assertEqual(target["selector"], '[data-testid="sign"]')
        self.assertNotIn(target["selector"], target["fallbacks"])
        self.assertLessEqual(len(target["fallbacks"]), 3)
        self.assertEqual(len(target["selectors"]), len(candidates))
        self.assertIn("unique", target["selectors"][0])

    def test_limit(self):
        candidates = build_selectors(descriptor(id="form0_sign", attrs={"data-testid": "sign"}))
        target = describe_target(candidates, limit=1)
        self.assertEqual(len(target["fallbacks"]), 1)

    def test_empty(self):
        target = describe_target([])
        self.assertIsNone(target["selector"])
        self.assertEqual(target["fallbacks"], [])


if __name__ == "__main__":
    unittest.main()
