"""Тесты очистки чувствительных данных."""

import unittest

from action_recorder.redact import redact_text, redact_url, sanitize_filename


class RedactUrlTest(unittest.TestCase):
    def test_fragment_is_removed(self):
        self.assertEqual(redact_url("https://1c.example/page#anchor"), "https://1c.example/page")

    def test_secret_query_values(self):
        url = "https://1c.example/api?token=abc123&session=xyz&code=0503164"
        self.assertEqual(
            redact_url(url),
            "https://1c.example/api?token=***&session=***&code=0503164",
        )

    def test_ordinary_query_is_kept(self):
        url = "https://1c.example/api?form=0503164&role=economist"
        self.assertEqual(redact_url(url), url)

    def test_long_url_is_truncated(self):
        self.assertLessEqual(len(redact_url("https://x/" + "a" * 2000)), 1001)

    def test_empty(self):
        self.assertEqual(redact_url(None), "")


class RedactTextTest(unittest.TestCase):
    def test_password_pair_is_masked(self):
        self.assertEqual(redact_text("password=secret123"), "password=***")

    def test_token_with_colon(self):
        self.assertEqual(redact_text("token: abc"), "token=***")

    def test_ordinary_text_is_kept(self):
        text = "Форма 0503164 подписана"
        self.assertEqual(redact_text(text), text)

    def test_phrase_without_value_is_kept(self):
        text = "введите пароль в окне"
        self.assertEqual(redact_text(text), text)

    def test_empty(self):
        self.assertEqual(redact_text(None), "")


class SanitizeFilenameTest(unittest.TestCase):
    def test_path_is_stripped(self):
        self.assertEqual(sanitize_filename("C:\\temp\\file.pdf"), "file.pdf")

    def test_bad_characters(self):
        self.assertEqual(sanitize_filename('a<b>c:d"e.txt'), "a_b_c_d_e.txt")

    def test_empty_uses_fallback(self):
        self.assertEqual(sanitize_filename(""), "file")
        self.assertEqual(sanitize_filename(None), "file")
        self.assertEqual(sanitize_filename(".."), "file")

    def test_long_name_is_cut(self):
        self.assertLessEqual(len(sanitize_filename("a" * 300 + ".txt")), 100)


if __name__ == "__main__":
    unittest.main()
