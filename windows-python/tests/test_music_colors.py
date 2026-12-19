import unittest

from core.music_colors import (
    CANCELLED_QUEUE_COLOR,
    DEFAULT_PLAYER_COLOR,
    RGB_COLORS,
    normalize_hex_color,
    normalized_accent_index,
    resolve_player_color,
    resolve_queue_color,
)


class MusicColorPaletteTests(unittest.TestCase):
    def test_keeps_original_six_and_fourteen_unique_rgb_colors(self):
        self.assertEqual(RGB_COLORS[:6], (
            0xFF5C8A, 0xFFB347, 0xF5E663, 0x59D98E, 0x45C8FF, 0xB16CFF
        ))
        self.assertEqual(len(RGB_COLORS), 14)
        self.assertEqual(len(set(RGB_COLORS)), len(RGB_COLORS))
        self.assertTrue(all(0 <= color <= 0xFFFFFF for color in RGB_COLORS))

    def test_rgb_rotation_wraps_positive_negative_and_non_numeric_indexes(self):
        settings = {"playerColorMode": "rgb", "playerColor": DEFAULT_PLAYER_COLOR}
        for index, color in enumerate(RGB_COLORS):
            self.assertEqual(resolve_player_color(settings, index), color)
            self.assertEqual(resolve_queue_color(settings, index), color)
        self.assertEqual(resolve_player_color(settings, 14), RGB_COLORS[0])
        self.assertEqual(resolve_queue_color(settings, -1), RGB_COLORS[-1])
        self.assertEqual(normalized_accent_index(float("inf")), 0)
        self.assertEqual(normalized_accent_index("invalid"), 0)
        self.assertEqual(normalized_accent_index(2.9), 2)

    def test_static_hex_color_is_normalized_and_shared_with_queue(self):
        settings = {"playerColorMode": "static", "playerColor": "#12aBcD"}
        self.assertEqual(normalize_hex_color("#12aBcD"), "#12ABCD")
        self.assertEqual(resolve_player_color(settings), 0x12ABCD)
        self.assertEqual(resolve_queue_color(settings), 0x12ABCD)

    def test_default_and_cancelled_queue_colors(self):
        self.assertEqual(normalize_hex_color("default"), DEFAULT_PLAYER_COLOR)
        self.assertEqual(normalize_hex_color(""), DEFAULT_PLAYER_COLOR)
        self.assertEqual(resolve_player_color({}), 0x5865F2)
        self.assertEqual(
            resolve_queue_color({"playerColorMode": "rgb"}, 3, cancelled=True),
            CANCELLED_QUEUE_COLOR,
        )
        self.assertEqual(
            resolve_queue_color({"playerColorMode": "static", "playerColor": "#123456"}, 3, True),
            CANCELLED_QUEUE_COLOR,
        )

    def test_invalid_hex_values_are_rejected(self):
        for value in ("#123", "#12345G", "#12345678", "red", "rgb"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_hex_color(value)


if __name__ == "__main__":
    unittest.main()
