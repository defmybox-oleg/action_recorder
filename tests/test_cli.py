"""Тесты командной строки."""

import contextlib
import io
import unittest

from action_recorder.cli import build_parser, main, parse_params


class ParseParamsTest(unittest.TestCase):
    def test_single(self):
        self.assertEqual(parse_params(["роль=Экономист"]), {"роль": "Экономист"})

    def test_empty_value(self):
        self.assertEqual(parse_params(["код="]), {"код": ""})

    def test_value_with_equals(self):
        self.assertEqual(parse_params(["a=b=c"]), {"a": "b=c"})

    def test_missing_separator(self):
        with self.assertRaises(ValueError):
            parse_params(["роль"])

    def test_missing_name(self):
        with self.assertRaises(ValueError):
            parse_params(["=значение"])


class ParserTest(unittest.TestCase):
    def test_record_defaults(self):
        args = build_parser().parse_args(["record", "--url", "https://1c.example"])
        self.assertEqual(args.command, "record")
        self.assertEqual(args.url, "https://1c.example")
        self.assertEqual(args.browser, "bundled")
        self.assertTrue(args.native_input)
        self.assertEqual(args.param, [])

    def test_record_param_repeated(self):
        args = build_parser().parse_args(
            ["record", "--url", "u", "--param", "a=1", "--param", "b=2"]
        )
        self.assertEqual(args.param, ["a=1", "b=2"])

    def test_record_requires_url(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                build_parser().parse_args(["record"])

    def test_check_browser_defaults(self):
        args = build_parser().parse_args(["check-browser"])
        self.assertEqual(args.browser, "bundled")
        self.assertEqual(args.cdp, "http://127.0.0.1:9222")

    def test_unknown_browser_mode(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                build_parser().parse_args(["check-browser", "--browser", "firefox"])


class MainTest(unittest.TestCase):
    def test_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["version"])
        self.assertEqual(code, 0)
        self.assertIn("action_recorder", out.getvalue())
        self.assertIn("Python", out.getvalue())

    def test_record_exe_without_path_exits(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                main(["record", "--url", "u", "--browser", "exe"])

    def test_bad_param_exits(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                main(["record", "--url", "u", "--param", "broken"])


if __name__ == "__main__":
    unittest.main()
