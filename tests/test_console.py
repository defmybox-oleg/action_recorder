"""Тесты команд оператора."""

import unittest

from action_recorder.console import parse_command


class ParseCommandTest(unittest.TestCase):
    def test_empty_is_none(self):
        self.assertIsNone(parse_command(""))
        self.assertIsNone(parse_command("   "))

    def test_short_and_full_forms(self):
        for text in ("m", "mark"):
            self.assertEqual(parse_command(text).name, "mark")
        for text in ("s", "stop"):
            self.assertEqual(parse_command(text).name, "stop")
        for text in ("p", "pause"):
            self.assertEqual(parse_command(text).name, "pause")

    def test_case_insensitive(self):
        self.assertEqual(parse_command("STOP").name, "stop")

    def test_note_with_text(self):
        command = parse_command("n форма 0503164")
        self.assertEqual(command.name, "note")
        self.assertEqual(command.arg, "форма 0503164")

    def test_note_without_text(self):
        with self.assertRaises(ValueError):
            parse_command("n")

    def test_unknown(self):
        with self.assertRaises(ValueError):
            parse_command("xyz")

    def test_arg_ignored_for_other_commands(self):
        command = parse_command("m лишний текст")
        self.assertEqual(command.name, "mark")
        self.assertEqual(command.arg, "")


if __name__ == "__main__":
    unittest.main()
