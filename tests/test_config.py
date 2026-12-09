"""Тесты настроек и распознавания секретных имён."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from action_recorder.config import Settings, looks_secret, name_tokens, redact_path


class NameTokensTest(unittest.TestCase):
    def test_snake_case(self):
        self.assertEqual(name_tokens("user_password"), {"user", "password"})

    def test_camel_case(self):
        self.assertEqual(name_tokens("smsCode"), {"sms", "code"})

    def test_empty(self):
        self.assertEqual(name_tokens(None), set())
        self.assertEqual(name_tokens(""), set())


class LooksSecretTest(unittest.TestCase):
    def test_password_field(self):
        self.assertTrue(looks_secret("user_password"))

    def test_pin_upper(self):
        self.assertTrue(looks_secret("PIN"))

    def test_sms_code(self):
        self.assertTrue(looks_secret("smsCode"))

    def test_token_value(self):
        self.assertTrue(looks_secret("tokenValue"))

    def test_form_code_is_not_secret(self):
        self.assertFalse(looks_secret("form_code"))

    def test_postcode_is_not_secret(self):
        self.assertFalse(looks_secret("postcode"))

    def test_passport_is_not_secret(self):
        self.assertFalse(looks_secret("passport"))

    def test_search_is_not_secret(self):
        self.assertFalse(looks_secret("search"))

    def test_any_of_several_names(self):
        self.assertTrue(looks_secret(None, "Код", "control_password"))

    def test_russian_label(self):
        self.assertTrue(looks_secret("Пароль"))
        self.assertTrue(looks_secret("ПИН-код"))


class RedactPathTest(unittest.TestCase):
    def test_home_directory_is_hidden(self):
        path = Path.home() / "secret" / "file.txt"
        redacted = redact_path(path)
        self.assertTrue(redacted.startswith("%USERPROFILE%"))
        self.assertNotIn(str(Path.home()), redacted)

    def test_foreign_path_is_kept(self):
        self.assertEqual(redact_path("D:/data/file.txt"), "D:/data/file.txt")


class SettingsTest(unittest.TestCase):
    def test_ensure_runtime_creates_dirs(self):
        with TemporaryDirectory() as tmp:
            settings = replace(Settings(), root=Path(tmp))
            settings.ensure_runtime()
            self.assertTrue(settings.runtime_dir.is_dir())
            self.assertTrue(settings.downloads_dir.is_dir())

    def test_defaults(self):
        settings = Settings()
        self.assertEqual(settings.settle_quiet_ms, 300)
        self.assertGreater(settings.settle_timeout_ms, settings.settle_quiet_ms)
        self.assertEqual(settings.max_table_rows, 200)


if __name__ == "__main__":
    unittest.main()
