import unittest

from kirin_bot.core.presence_policy import (
    default_config,
    effective_activity,
    make_chat_activity,
    normalize_activity,
    normalize_config,
    normalize_interval,
)


class PresenceValidationTests(unittest.TestCase):
    def test_normalizes_activity_and_whitespace(self):
        self.assertEqual(
            normalize_activity(" Listening ", "  Music\n  Test\t"),
            {"type": "listening", "text": "Music Test"},
        )

    def test_rejects_invalid_activity_text_and_control_characters(self):
        for activity_type, text in (("custom", "Hi"), ("playing", "  "), ("playing", "a\x01b")):
            with self.subTest(activity_type=activity_type, text=text):
                with self.assertRaises(ValueError):
                    normalize_activity(activity_type, text)

    def test_interval_bounds_and_numeric_strings(self):
        self.assertEqual(normalize_interval("60"), 60)
        for value in (29, 3601, 45.5, "not-a-number"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_interval(value)

    def test_normalizes_invalid_saved_values_to_defaults(self):
        self.assertEqual(normalize_config({"mode": "auto", "manual": {"type": "bad", "text": ""}, "auto": {"intervalSeconds": 4}}), {
            "version": 1,
            "mode": "auto",
            "manual": {"type": "playing", "text": "/help"},
            "auto": {"intervalSeconds": 45},
        })
        self.assertEqual(normalize_config(None), default_config())


class ChatActivityTests(unittest.TestCase):
    def test_typing_and_message_states(self):
        typing = make_chat_activity("typing")
        message = make_chat_activity("message")
        self.assertEqual((typing["type"], typing["text"], typing["duration_ms"]), ("watching", "Discord Chat", 8000))
        self.assertEqual((message["type"], message["text"], message["duration_ms"]), ("playing", "Discord Chat", 6000))

    def test_music_request_detects_playlist_and_clamps_duration(self):
        request = make_chat_activity("music_request", "https://music.youtube.com/playlist?list=PLabc", 90000)
        self.assertEqual(request["text"], "YouTube Playlist")
        self.assertEqual(request["duration_ms"], 60000)
        self.assertIsNone(make_chat_activity("music_request", "  "))


class PresencePriorityTests(unittest.TestCase):
    def setUp(self):
        self.config = {"mode": "auto", "manual": {"type": "playing", "text": "manual"}, "auto": {"intervalSeconds": 45}}

    def test_manual_mode_overrides_everything(self):
        result = effective_activity(default_config(), {"state": "playing", "title": "Track"}, make_chat_activity("typing"))
        self.assertEqual(result, {"type": "playing", "text": "/help", "source": "manual", "state": "manual"})

    def test_priority_voice_reconnect_then_music_request_then_playback_then_chat(self):
        music_request = make_chat_activity("music_request", "Song Name")
        typing = make_chat_activity("typing")
        self.assertEqual(effective_activity(self.config, {"state": "reconnecting"}, music_request)["text"], "Voice Connection")
        self.assertEqual(effective_activity(self.config, {"state": "playing", "title": "Track"}, music_request)["text"], "Song Name")
        self.assertEqual(effective_activity(self.config, {"state": "playing", "title": "Track"}, typing)["text"], "Track")
        self.assertEqual(effective_activity(self.config, {"state": "paused"}, typing)["text"], "Music • Paused")
        self.assertEqual(effective_activity(self.config, {"state": "idle"}, typing)["text"], "Discord Chat")

    def test_idle_rotation_is_deterministic(self):
        self.assertEqual(effective_activity(self.config, rotation_index=0)["text"], "/play • /help")
        self.assertEqual(effective_activity(self.config, rotation_index=1)["text"], "Kirin Bots")
        self.assertEqual(effective_activity(self.config, rotation_index=2)["text"], "Music Commands")


if __name__ == "__main__":
    unittest.main()
