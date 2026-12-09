"""Тесты человеческой инструкции steps.md."""

import unittest

from action_recorder.steps_md import describe_step, render_steps


def step(**overrides):
    base = {"action": "click", "target": {"accName": "Подписать"}, "input": {}}
    base.update(overrides)
    return base


class DescribeStepTest(unittest.TestCase):
    def test_click(self):
        self.assertEqual(describe_step(step()), "Нажать «Подписать»")

    def test_fill(self):
        text = describe_step(
            step(action="fill", target={"accName": "Роль"}, input={"text": "Экономист"})
        )
        self.assertEqual(text, "Ввести «Экономист» в поле «Роль»")

    def test_masked_fill_hides_value(self):
        text = describe_step(
            step(
                action="fill",
                target={"accName": "Пароль"},
                input={"text": None, "masked": True, "length": 10},
            )
        )
        self.assertIn("секретное значение", text)
        self.assertNotIn("10", text)

    def test_select(self):
        text = describe_step(
            step(
                action="select",
                target={"accName": "Роль исполнителя"},
                input={"selected": "Экономист"},
            )
        )
        self.assertEqual(text, "Выбрать «Экономист» в списке «Роль исполнителя»")

    def test_check_and_uncheck(self):
        self.assertEqual(describe_step(step(action="check")), "Поставить галочку «Подписать»")
        self.assertEqual(describe_step(step(action="uncheck")), "Снять галочку «Подписать»")

    def test_press_with_modifiers(self):
        text = describe_step(
            step(
                action="press",
                target={"accName": "Номер формы"},
                input={"key": "a", "modifiers": ["Ctrl"], "editable": True},
            )
        )
        self.assertEqual(text, "Нажать Ctrl+a в поле «Номер формы»")

    def test_dialog(self):
        text = describe_step(
            step(
                action="dialog",
                target=None,
                input={"message": "Удалить форму?", "action": "accept"},
            )
        )
        self.assertEqual(text, "Подтвердить сообщение «Удалить форму?»")

    def test_manual_wait(self):
        text = describe_step(
            step(
                action="manual_wait",
                target=None,
                manual_reason="user_marked",
                input={"duration_ms": 2500},
                human=True,
            )
        )
        self.assertIn("Человек: отмечено оператором", text)
        self.assertIn("2.5 с", text)

    def test_human_and_note_are_marked(self):
        text = describe_step(step(human=True, note="выбор сертификата"))
        self.assertIn("выбор сертификата", text)
        self.assertIn("здесь действует человек", text)

    def test_wait_is_appended(self):
        text = describe_step(step(wait_for={"text": "меню открылось"}))
        self.assertIn("ожидание: меню открылось", text)


class RenderStepsTest(unittest.TestCase):
    def scenario(self, **overrides):
        base = {
            "name": "Подписание",
            "comment": "роль Экономист",
            "created_at": "2026-12-09T12:00:00",
            "params": {"фамилия": "Иванов"},
            "steps": [
                step(),
                step(
                    action="fill",
                    target={"accName": "Роль"},
                    input={"text": "Экономист"},
                ),
            ],
        }
        base.update(overrides)
        return base

    def test_header_and_numbering(self):
        text = render_steps(self.scenario())
        self.assertIn("# Подписание", text)
        self.assertIn("роль Экономист", text)
        self.assertIn("Параметры: фамилия=Иванов", text)
        self.assertIn("1. Нажать «Подписать»", text)
        self.assertIn("2. Ввести «Экономист» в поле «Роль»", text)

    def test_noise_is_hidden(self):
        steps = [step(), step(action="scroll", noise=True, target=None)]
        text = render_steps(self.scenario(steps=steps))
        self.assertNotIn("Прокрутить", text)
        self.assertIn("служебных шагов", text)

    def test_marked_repeat(self):
        text = render_steps(
            self.scenario(suggested_repeat={"from": 1, "to": 2, "why": "оператор отметил"})
        )
        self.assertIn("Повторяющийся блок: шаги 1–2", text)

    def test_missing_repeat_is_explained(self):
        text = render_steps(self.scenario())
        self.assertIn("Границы повторяющегося блока не отмечены", text)


if __name__ == "__main__":
    unittest.main()
