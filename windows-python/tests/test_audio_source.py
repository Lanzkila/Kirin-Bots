from __future__ import annotations

import shlex
import unittest
from types import SimpleNamespace

from runtime.audio_source import (
    build_before_options,
    build_filter_chain,
    create_ffmpeg_opus_source,
    normalize_equalizer,
    normalize_volume,
)


class AudioSourceFactoryTests(unittest.TestCase):
    def test_volume_normalization_matches_player_bounds(self):
        self.assertEqual(normalize_volume(70), 70)
        self.assertEqual(normalize_volume(9), 10)
        self.assertEqual(normalize_volume(151), 150)
        self.assertEqual(normalize_volume(70.6), 71)
        for invalid in (True, float("nan"), float("inf"), "loud"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                normalize_volume(invalid)

    def test_filter_chain_supports_legacy_audio_filters_and_equalizer(self):
        chain = build_filter_chain(
            volume=85, filter_name="bass",
            equalizer={"bass": 6, "mid": -2, "treble": 5},
        )
        self.assertTrue(chain.startswith("volume=0.85,bass="))
        self.assertIn("equalizer=f=100:t=o:w=2:g=6", chain)
        self.assertIn("equalizer=f=1000:t=o:w=2:g=-2", chain)
        self.assertIn("equalizer=f=10000:t=o:w=2:g=5", chain)
        self.assertEqual(normalize_equalizer({"bass": 99}), {
            "bass": 12, "mid": 0, "treble": 0
        })
        karaoke = build_filter_chain(filter_name="off", karaoke_mode=True)
        self.assertIn("pan=stereo|c0=c0-c1|c1=c1-c0", karaoke)
        legacy_karaoke = build_filter_chain(filter_name="karaoke")
        self.assertEqual(legacy_karaoke.count("pan=stereo"), 1)
        with self.assertRaises(ValueError):
            build_filter_chain(filter_name="unknown")

    def test_all_node_audio_filter_presets_keep_exact_ffmpeg_parameters(self):
        self.assertEqual(
            build_filter_chain(filter_name="bass"),
            "volume=0.70,bass=g=8:f=110:w=0.6",
        )
        self.assertEqual(
            build_filter_chain(filter_name="nightcore"),
            "volume=0.70,asetrate=48000*1.15,aresample=48000,atempo=0.869565",
        )
        self.assertEqual(
            build_filter_chain(filter_name="vaporwave"),
            "volume=0.70,asetrate=48000*0.85,aresample=48000,atempo=1.17647",
        )
        self.assertEqual(
            build_filter_chain(filter_name="karaoke"),
            "volume=0.70,pan=stereo|c0=c0-c1|c1=c1-c0",
        )

    def test_before_options_adds_bounded_seek_and_stream_reconnect(self):
        options = shlex.split(build_before_options(12.3456))
        self.assertIn("-reconnect", options)
        self.assertIn("-reconnect_streamed", options)
        self.assertEqual(options[-2:], ["-ss", "12.346"])
        with self.assertRaises(ValueError):
            build_before_options(-1)
        with self.assertRaises(ValueError):
            build_before_options(float("inf"))

    def test_factory_builds_opus_source_with_validated_arguments(self):
        captured = {}
        def fake_source(url, **kwargs):
            captured["url"] = url
            captured.update(kwargs)
            return object()
        fake_discord = SimpleNamespace(FFmpegOpusAudio=fake_source)

        source = create_ffmpeg_opus_source(
            "https://cdn.example.test/audio?token=abc%2Fdef",
            ffmpeg_path="C:/Tools/ffmpeg.exe",
            volume=70, filter_name="nightcore", seek_seconds=30,
            discord_module=fake_discord,
        )
        self.assertIsNotNone(source)
        self.assertEqual(captured["url"], "https://cdn.example.test/audio?token=abc%2Fdef")
        self.assertEqual(captured["executable"], "C:/Tools/ffmpeg.exe")
        self.assertEqual(captured["codec"], "libopus")
        self.assertEqual(captured["bitrate"], 128)
        self.assertIn("-ss 30.000", captured["before_options"])
        self.assertIn("volume=0.70", captured["options"])
        self.assertIn("atempo=0.869565", captured["options"])
        self.assertIn("-vn", captured["options"])

    def test_factory_rejects_unsafe_source_and_ffmpeg_executable(self):
        fake = SimpleNamespace(FFmpegOpusAudio=lambda *_args, **_kwargs: object())
        for url in ("file:///etc/passwd", "javascript:alert(1)", "https://"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                create_ffmpeg_opus_source(url, discord_module=fake)
        with self.assertRaises(ValueError):
            create_ffmpeg_opus_source(
                "https://cdn.example.test/audio", ffmpeg_path="", discord_module=fake
            )


if __name__ == "__main__":
    unittest.main()
