import unittest

from core.prefix import (
    DEFAULT_PREFIX,
    ParsedPrefixCommand,
    is_valid_prefix,
    parse_prefix_command,
)


class PrefixValidationTests(unittest.TestCase):
    def test_default_prefix_and_allowed_symbols(self):
        self.assertEqual(DEFAULT_PREFIX, "~")
        for prefix in ("=", "!!", "??", ".", "§", "😀"):
            with self.subTest(prefix=prefix):
                self.assertTrue(is_valid_prefix(prefix))

    def test_rejects_invalid_length_whitespace_alphanumeric_and_reserved_symbols(self):
        for prefix in ("", "!!!!", "a", "7", "/", "@", "#", "<", ">", chr(96), "a!", " !", "😀😀"):
            with self.subTest(prefix=prefix):
                self.assertFalse(is_valid_prefix(prefix))
        self.assertFalse(is_valid_prefix(None))
        self.assertFalse(is_valid_prefix(7))

    def test_uses_javascript_utf16_length_for_non_bmp_symbols(self):
        self.assertTrue(is_valid_prefix("😀"))
        self.assertFalse(is_valid_prefix("😀😀"))


class PrefixCommandParsingTests(unittest.TestCase):
    def test_parses_command_and_optional_arguments(self):
        self.assertEqual(parse_prefix_command("~p"), ParsedPrefixCommand("p", None))
        self.assertEqual(
            parse_prefix_command("  ~p   nama lagu  "),
            ParsedPrefixCommand("p", "nama lagu"),
        )
        self.assertEqual(
            parse_prefix_command("~PLAY https://youtu.be/abcdefghijk"),
            ParsedPrefixCommand("PLAY", "https://youtu.be/abcdefghijk"),
        )

    def test_escapes_regex_symbols_in_custom_prefix(self):
        self.assertEqual(parse_prefix_command("!!help", "!!"), ParsedPrefixCommand("help", None))
        self.assertEqual(parse_prefix_command(".p song", "."), ParsedPrefixCommand("p", "song"))
        self.assertEqual(parse_prefix_command("[p song", "["), ParsedPrefixCommand("p", "song"))
        self.assertIsNone(parse_prefix_command("ap song", "a?"))

    def test_rejects_missing_prefix_or_non_letter_command(self):
        for content in ("p song", "~123", "~p?", "~~p", ""):
            with self.subTest(content=content):
                self.assertIsNone(parse_prefix_command(content))
        self.assertIsNone(parse_prefix_command("~help", ""))


if __name__ == "__main__":
    unittest.main()
