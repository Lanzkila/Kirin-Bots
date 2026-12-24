from __future__ import annotations

import asyncio
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from runtime.youtube import (
    VIDEO_PANEL_REFRESH_PREFIX,
    VIDEO_PLAYER_PANEL_FOOTER,
    YouTubeRuntime,
    check_embeddability,
    register_youtube_commands,
)


class FakeEmbed:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.fields = []
        self.author = None
        self.image = None
        self.footer = None

    def set_author(self, **kwargs):
        self.author = SimpleNamespace(**kwargs)

    def add_field(self, **kwargs):
        self.fields.append(kwargs)

    def set_image(self, **kwargs):
        self.image = SimpleNamespace(**kwargs)

    def set_footer(self, **kwargs):
        self.footer = SimpleNamespace(**kwargs)


class FakeView:
    def __init__(self, *, timeout=180):
        self.timeout = timeout
        self.children = []

    def add_item(self, item):
        self.children.append(item)


class FakeButton:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.callback = None


class FakeFile:
    def __init__(self, fp, *, filename):
        self.fp = fp
        self.filename = filename


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "no-mentions"


class FakeDiscord:
    Embed = FakeEmbed
    File = FakeFile
    AllowedMentions = FakeAllowedMentions
    ButtonStyle = SimpleNamespace(link=5, secondary=2)
    ui = SimpleNamespace(View=FakeView, Button=FakeButton)


class FakeChannel:
    def __init__(self, *, embed_links=True, can_send=True):
        self.guild = SimpleNamespace(me=SimpleNamespace(id="bot-1"))
        self.permissions = SimpleNamespace(
            view_channel=True,
            send_messages=can_send,
            embed_links=embed_links,
            attach_files=True,
        )
        self.payloads = []
        self.messages = []

    def is_text_based(self):
        return True

    def permissions_for(self, _member):
        return self.permissions

    async def send(self, content=None, **kwargs):
        payload = dict(kwargs)
        if content is not None:
            payload["content"] = content
        message = FakeMessage(
            author=SimpleNamespace(id="bot-1"),
            embeds=[payload["embed"]] if payload.get("embed") else [],
        )
        message.payload = payload
        self.payloads.append(payload)
        self.messages.append(message)
        return message


class FakeMessage:
    def __init__(self, *, author, embeds=None):
        self.author = author
        self.embeds = list(embeds or [])
        self.attachments = []
        self.edits = []

    async def edit(self, **kwargs):
        self.edits.append(kwargs)
        if "embed" in kwargs:
            self.embeds = [kwargs["embed"]]
        return self


class FakeYtDlp:
    def __init__(self):
        self.fetch_youtube_metadata = AsyncMock(return_value={
            "title": "Kirin Video",
            "channel": "Kirin Channel",
            "description": "Video description",
            "duration": 3661,
            "thumbnail": "https://i.ytimg.com/vi/abcdefghijk/maxresdefault.jpg",
            "formats": [{"height": 1080}],
        })


class FakeBot:
    def __init__(self):
        self.bridge_commands = {}
        self.prefix_commands = {}

    def bridge_command(self, *, name, description):
        def decorate(callback):
            self.bridge_commands[name] = callback
            return callback
        return decorate

    def command(self, *, name):
        def decorate(callback):
            self.prefix_commands[name] = callback
            return callback
        return decorate


class FakeBridge:
    @staticmethod
    def bridge_option(*_args, **_kwargs):
        return lambda callback: callback


class FakeContext:
    def __init__(self, channel, *, is_app=False):
        self.channel = channel
        self.guild = channel.guild
        self.is_app = is_app
        self.response_calls = []
        self.defer = AsyncMock()

    async def respond(self, content=None, **kwargs):
        self.response_calls.append((content, kwargs))


class YouTubeRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ytdlp = FakeYtDlp()
        self.runtime = YouTubeRuntime(
            self.ytdlp,
            logging.getLogger("test.youtube.runtime"),
            discord_module=FakeDiscord,
        )

    async def test_prepare_normalizes_youtube_music_share_and_keeps_video_metadata(self):
        result = await self.runtime.prepare_player_request(
            "https://music.youtube.com/watch?v=abcdefghijk&list=RDAMVMabcdefghijk"
        )
        self.assertEqual(result["status"], "VIDEO_PLAYER_READY")
        self.assertEqual(result["watchUrl"], "https://www.youtube.com/watch?v=abcdefghijk")
        self.assertTrue(result["metadataAvailable"])
        self.assertEqual(result["metadata"]["title"], "Kirin Video")

    async def test_metadata_failure_does_not_block_native_youtube_preview(self):
        self.ytdlp.fetch_youtube_metadata.side_effect = RuntimeError("yt-dlp temporarily unavailable")
        result = await self.runtime.prepare_player_request("https://youtu.be/abcdefghijk")
        self.assertEqual(result["status"], "VIDEO_PLAYER_READY")
        self.assertFalse(result["metadataAvailable"])
        self.assertIn("_lookupError", result["metadata"])

    async def test_invalid_youtube_link_is_rejected_before_metadata_extraction(self):
        result = await self.runtime.prepare_player_request("https://example.com/watch?v=abcdefghijk")
        self.assertEqual(result["status"], "INVALID_YOUTUBE_URL")
        self.ytdlp.fetch_youtube_metadata.assert_not_awaited()

    async def test_send_player_posts_native_preview_then_separate_metadata_panel(self):
        channel = FakeChannel(embed_links=True)
        result = await self.runtime.send_player_to_channel(channel, "https://youtu.be/abcdefghijk")

        self.assertEqual(result["status"], "VIDEO_PLAYER_PANEL_SENT")
        self.assertTrue(result["previewAllowed"])
        self.assertEqual(len(channel.payloads), 2)
        self.assertEqual(
            channel.payloads[0]["content"],
            "https://www.youtube.com/watch?v=abcdefghijk",
        )
        panel = channel.payloads[1]
        self.assertEqual(panel["embed"].title, "Kirin Video")
        self.assertEqual(panel["embed"].author.name, "KIRIN VIDEO PLAYER")
        self.assertEqual(panel["embed"].footer.text, VIDEO_PLAYER_PANEL_FOOTER)
        self.assertEqual(panel["embed"].fields[2]["value"], "1080p maksimum sumber")
        self.assertEqual(len(panel["view"].children), 2)
        self.assertEqual(panel["view"].children[1].custom_id, VIDEO_PANEL_REFRESH_PREFIX + "abcdefghijk")

    async def test_missing_embed_links_permission_sends_preview_without_panel(self):
        channel = FakeChannel(embed_links=False)
        result = await self.runtime.send_player_to_channel(channel, "https://youtu.be/abcdefghijk")
        self.assertEqual(result["status"], "VIDEO_PREVIEW_SENT")
        self.assertFalse(result["previewAllowed"])
        self.assertEqual(len(channel.payloads), 1)

    async def test_missing_send_permission_stops_before_any_discord_message(self):
        channel = FakeChannel(can_send=False)
        result = await self.runtime.send_player_to_channel(channel, "https://youtu.be/abcdefghijk")
        self.assertEqual(result["status"], "MISSING_CHANNEL_PERMISSIONS")
        self.assertEqual(channel.payloads, [])

    async def test_refresh_only_edits_bot_owned_youtube_player_panel(self):
        channel = FakeChannel()
        await self.runtime.send_player_to_channel(channel, "https://youtu.be/abcdefghijk")
        panel_message = channel.messages[1]
        interaction = SimpleNamespace(
            custom_id=VIDEO_PANEL_REFRESH_PREFIX + "abcdefghijk",
            message=panel_message,
            client=SimpleNamespace(user=SimpleNamespace(id="bot-1")),
            response=SimpleNamespace(is_done=lambda: False, defer=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
            data={},
        )

        self.ytdlp.fetch_youtube_metadata.return_value = {
            "title": "Updated title",
            "channel": "Updated channel",
            "duration": 120,
            "formats": [{"height": 720}],
        }
        result = await self.runtime.refresh_panel(interaction)

        self.assertEqual(result["status"], "VIDEO_PANEL_REFRESHED")
        interaction.response.defer.assert_awaited_once()
        self.assertEqual(len(panel_message.edits), 1)
        self.assertEqual(panel_message.edits[0]["embed"].title, "Updated title")
        self.assertEqual(panel_message.edits[0]["embed"].fields[2]["value"], "720p maksimum sumber")

    async def test_refresh_rejects_a_panel_not_authored_by_this_bot(self):
        message = FakeMessage(
            author=SimpleNamespace(id="another-bot"),
            embeds=[SimpleNamespace(footer=SimpleNamespace(text=VIDEO_PLAYER_PANEL_FOOTER))],
        )
        interaction = SimpleNamespace(
            custom_id=VIDEO_PANEL_REFRESH_PREFIX + "abcdefghijk",
            message=message,
            client=SimpleNamespace(user=SimpleNamespace(id="bot-1")),
            response=SimpleNamespace(is_done=lambda: False, defer=AsyncMock()),
        )
        result = await self.runtime.refresh_panel(interaction)
        self.assertEqual(result["status"], "INVALID_VIDEO_PANEL")
        interaction.response.defer.assert_not_awaited()

    async def test_oembed_401_is_uncertain_and_stops_attachment_inspection(self):
        class Response:
            status = 401

            async def json(self):
                return {}

        result = await check_embeddability(
            {"videoId": "abcdefghijk", "canonicalUrl": "https://www.youtube.com/watch?v=abcdefghijk"},
            fetch_impl=lambda *_args, **_kwargs: Response(),
        )
        self.assertEqual(result["status"], "PRECHECK_UNAVAILABLE")
        self.assertIn("tidak membuktikan", result["reason"])

        inspected = await self.runtime.inspect_youtube(
            "https://youtu.be/abcdefghijk",
            fetch_impl=lambda *_args, **_kwargs: Response(),
        )
        self.assertEqual(inspected["status"], "PRECHECK_UNAVAILABLE")
        self.ytdlp.fetch_youtube_metadata.assert_not_awaited()

    async def test_oembed_403_and_404_are_not_treated_as_success(self):
        class Response:
            def __init__(self, status):
                self.status = status

            async def json(self):
                return {}

        parsed = {
            "videoId": "abcdefghijk",
            "canonicalUrl": "https://www.youtube.com/watch?v=abcdefghijk",
        }
        forbidden = await check_embeddability(
            parsed,
            fetch_impl=lambda *_args, **_kwargs: Response(403),
        )
        unavailable = await check_embeddability(
            parsed,
            fetch_impl=lambda *_args, **_kwargs: Response(404),
        )
        self.assertEqual(forbidden["status"], "ACCESS_RESTRICTED")
        self.assertEqual(unavailable["status"], "VIDEO_UNAVAILABLE")

    async def test_inspection_selects_native_mp4_candidate_after_oembed_precheck(self):
        class Response:
            status = 200

            async def json(self):
                return {"title": "oEmbed Title", "author_name": "oEmbed Channel"}

        self.ytdlp.fetch_youtube_metadata.return_value = {
            "title": "Metadata Title",
            "channel": "Metadata Channel",
            "duration": 120,
            "formats": [
                {
                    "format_id": "18",
                    "ext": "mp4",
                    "protocol": "https",
                    "url": "https://rr4---sn.example.googlevideo.com/videoplayback",
                    "acodec": "mp4a.40.2",
                    "vcodec": "avc1.42001E",
                    "height": 360,
                    "width": 640,
                    "filesize": 500_000,
                }
            ],
        }
        inspected = await self.runtime.inspect_youtube(
            "https://youtu.be/abcdefghijk",
            fetch_impl=lambda *_args, **_kwargs: Response(),
        )
        self.assertEqual(inspected["status"], "CANDIDATE_READY")
        self.assertEqual(inspected["candidate"]["formatId"], "18")
        self.assertEqual(inspected["title"], "Metadata Title")
        self.assertEqual(inspected["author"], "oEmbed Channel")

    async def test_inspection_detects_live_metadata_before_mp4_selection(self):
        class Response:
            status = 200

            async def json(self):
                return {"title": "Live title", "author_name": "Channel"}

        self.ytdlp.fetch_youtube_metadata.return_value = {
            "title": "Live title",
            "is_live": True,
            "live_status": "is_live",
            "concurrent_view_count": 1200,
            "formats": [],
        }
        inspected = await self.runtime.inspect_youtube(
            "https://youtu.be/abcdefghijk",
            fetch_impl=lambda *_args, **_kwargs: Response(),
        )
        self.assertEqual(inspected["status"], "LIVE_STREAM_DETECTED")
        self.assertEqual(inspected["liveStatus"], "is_live")
        self.assertEqual(inspected["liveMetadata"]["concurrent_view_count"], 1200)

    async def test_attachment_path_sends_mp4_and_separate_metadata_panel(self):
        class Response:
            status = 200

            async def json(self):
                return {"title": "Attachment", "author_name": "Channel"}

        channel = FakeChannel(embed_links=True)
        self.ytdlp.fetch_youtube_metadata.return_value = {
            "title": "Attachment Video",
            "channel": "Kirin",
            "description": "A video",
            "duration": 60,
            "thumbnail": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg",
            "formats": [],
        }
        candidate = {
            "formatId": "18",
            "height": 360,
            "width": 640,
        }
        media = {
            "buffer": b"\x00\x00\x00\x0cftypKirin",
            "bytes": 14,
            "compressed": False,
            "height": 360,
            "width": 640,
        }
        with patch("runtime.youtube.download_youtube_candidate", new=AsyncMock(return_value=media)):
            inspected = await self.runtime.send_to_channel(
                channel,
                "https://youtu.be/abcdefghijk",
                fetch_impl=lambda *_args, **_kwargs: Response(),
            )

        self.assertEqual(inspected["status"], "NO_DISCORD_FRIENDLY_MP4")
        self.assertEqual(channel.payloads, [])

        # Use a valid progressive candidate so the compatibility sender can attach it.
        self.ytdlp.fetch_youtube_metadata.return_value["formats"] = [{
            "format_id": "18",
            "ext": "mp4",
            "protocol": "https",
            "url": "https://rr4---sn.example.googlevideo.com/videoplayback",
            "acodec": "mp4a.40.2",
            "vcodec": "avc1.42001E",
            "height": 360,
            "width": 640,
            "filesize": 500_000,
        }]
        with patch("runtime.youtube.download_youtube_candidate", new=AsyncMock(return_value=media)) as download:
            result = await self.runtime.send_to_channel(
                channel,
                "https://youtu.be/abcdefghijk",
                fetch_impl=lambda *_args, **_kwargs: Response(),
            )
        self.assertEqual(result["status"], "ATTACHMENT_SENT")
        self.assertEqual(result["filename"], "Attachment Video.mp4")
        self.assertEqual(len(channel.payloads), 1)
        self.assertEqual(channel.payloads[0]["file"].filename, "Attachment Video.mp4")
        self.assertEqual(channel.payloads[0]["embed"].fields[2]["value"], "MP4")
        download.assert_awaited_once()

    async def test_attachment_path_requires_attach_files_permission(self):
        channel = FakeChannel()
        channel.permissions.attach_files = False
        result = await self.runtime.send_to_channel(channel, "https://youtu.be/abcdefghijk")
        self.assertEqual(result["status"], "MISSING_CHANNEL_PERMISSIONS")
        self.assertEqual(channel.payloads, [])
        self.ytdlp.fetch_youtube_metadata.assert_not_awaited()

    async def test_oversized_attachment_uses_ffmpeg_compression_path(self):
        class Response:
            status = 200

            async def json(self):
                return {"title": "Large", "author_name": "Channel"}

        channel = FakeChannel(embed_links=True)
        runtime = YouTubeRuntime(
            self.ytdlp,
            logging.getLogger("test.youtube.compression"),
            discord_module=FakeDiscord,
            ffmpeg_path="ffmpeg-test",
            max_upload_bytes=1024 * 1024,
            max_source_bytes=16 * 1024 * 1024,
        )
        self.ytdlp.fetch_youtube_metadata.return_value = {
            "title": "Large Video",
            "duration": 120,
            "formats": [{
                "format_id": "22",
                "ext": "mp4",
                "protocol": "https",
                "url": "https://rr4---sn.example.googlevideo.com/videoplayback",
                "acodec": "mp4a.40.2",
                "vcodec": "avc1.42001E",
                "height": 720,
                "width": 1280,
                "filesize": 2 * 1024 * 1024,
            }],
        }
        source = {
            "buffer": b"\x00\x00\x00\x0cftypSource",
            "bytes": 14,
            "compressed": False,
            "height": 720,
            "width": 1280,
        }
        compressed = {
            "buffer": b"\x00\x00\x00\x0cftypOutput",
            "bytes": 14,
            "compressed": True,
            "height": 360,
        }
        with (
            patch("runtime.youtube.download_youtube_candidate", new=AsyncMock(return_value=source)) as download,
            patch("runtime.youtube.transcode_mp4_for_discord", new=AsyncMock(return_value=compressed)) as transcode,
        ):
            result = await runtime.send_to_channel(
                channel,
                "https://youtu.be/abcdefghijk",
                fetch_impl=lambda *_args, **_kwargs: Response(),
            )

        self.assertEqual(result["status"], "ATTACHMENT_SENT")
        self.assertTrue(result["compressed"])
        download.assert_awaited_once()
        transcode.assert_awaited_once()
        self.assertEqual(transcode.await_args.kwargs["ffmpeg_path"], "ffmpeg-test")

    async def test_attachment_panel_refresh_preserves_existing_file(self):
        class Response:
            status = 200

            async def json(self):
                return {"title": "Video", "author_name": "Channel"}

        channel = FakeChannel(embed_links=True)
        self.ytdlp.fetch_youtube_metadata.return_value = {
            "title": "Attachment Video",
            "channel": "Channel",
            "duration": 60,
            "formats": [{
                "format_id": "18",
                "ext": "mp4",
                "protocol": "https",
                "url": "https://rr4---sn.example.googlevideo.com/videoplayback",
                "acodec": "mp4a.40.2",
                "vcodec": "avc1.42001E",
                "height": 360,
                "width": 640,
                "filesize": 500_000,
            }],
        }
        media = {
            "buffer": b"\x00\x00\x00\x0cftypKirin",
            "bytes": 13,
            "compressed": False,
            "height": 360,
        }
        with patch("runtime.youtube.download_youtube_candidate", new=AsyncMock(return_value=media)):
            sent = await self.runtime.send_to_channel(
                channel,
                "https://youtu.be/abcdefghijk",
                fetch_impl=lambda *_args, **_kwargs: Response(),
            )
        self.assertEqual(sent["status"], "ATTACHMENT_SENT")
        panel_message = channel.messages[0]
        retained = [SimpleNamespace(id="file-1", name="Attachment Video.mp4")]
        panel_message.attachments = retained

        self.ytdlp.fetch_youtube_metadata.return_value = {
            "title": "Refreshed attachment",
            "channel": "Channel updated",
            "duration": 90,
            "formats": [{
                "format_id": "22",
                "ext": "mp4",
                "protocol": "https",
                "url": "https://rr4---sn.example.googlevideo.com/videoplayback",
                "acodec": "mp4a.40.2",
                "vcodec": "avc1.42001E",
                "height": 720,
                "width": 1280,
                "filesize": 700_000,
            }],
        }
        interaction = SimpleNamespace(
            custom_id=VIDEO_PANEL_REFRESH_PREFIX + "abcdefghijk",
            message=panel_message,
            client=SimpleNamespace(user=SimpleNamespace(id="bot-1")),
            response=SimpleNamespace(is_done=lambda: False, defer=AsyncMock()),
            data={},
        )
        refreshed = await self.runtime.refresh_panel(interaction)
        self.assertEqual(refreshed["status"], "VIDEO_PANEL_REFRESHED")
        self.assertEqual(panel_message.edits[0]["attachments"], retained)
        self.assertEqual(panel_message.edits[0]["embed"].title, "Refreshed attachment")
        self.assertEqual(panel_message.edits[0]["embed"].fields[1]["value"], "720p")

    async def test_retained_live_panel_helper_sends_preview_and_status_panel(self):
        channel = FakeChannel(embed_links=True)
        parsed = {
            "videoId": "abcdefghijk",
            "canonicalUrl": "https://www.youtube.com/watch?v=abcdefghijk",
        }
        metadata = {
            "title": "Live Session",
            "channel": "Kirin Live",
            "description": "A live session",
            "is_live": True,
            "live_status": "is_live",
            "concurrent_view_count": 12345,
            "duration": 3600,
            "thumbnail": "https://i.ytimg.com/vi/abcdefghijk/maxresdefault.jpg",
        }
        result = await self.runtime.send_live_link_to_channel(channel, parsed, metadata=metadata)
        self.assertEqual(result["status"], "LIVE_PANEL_SENT")
        self.assertEqual(len(channel.payloads), 2)
        self.assertEqual(channel.payloads[0]["content"], "https://www.youtube.com/live/abcdefghijk")
        embed = channel.payloads[1]["embed"]
        self.assertEqual(embed.author.name, "KIRIN LIVE PLAYER")
        self.assertEqual(embed.footer.text, "Kirin-Bots · YouTube Live")
        self.assertEqual(embed.fields[0]["value"], "🔴 LIVE NOW")
        self.assertEqual(embed.fields[1]["value"], "12,345")

    async def test_retained_live_panel_refresh_checks_owner_and_updates_status(self):
        channel = FakeChannel(embed_links=True)
        parsed = {
            "videoId": "abcdefghijk",
            "canonicalUrl": "https://www.youtube.com/watch?v=abcdefghijk",
        }
        sent = await self.runtime.send_live_link_to_channel(
            channel,
            parsed,
            metadata={"title": "Live", "is_live": True},
        )
        self.assertEqual(sent["status"], "LIVE_PANEL_SENT")
        panel_message = channel.messages[1]
        self.ytdlp.fetch_youtube_metadata.return_value = {
            "title": "Upcoming Live",
            "is_upcoming": True,
            "live_status": "is_upcoming",
            "release_timestamp": 1893456000,
        }
        interaction = SimpleNamespace(
            custom_id="kirin:ytlive:refresh:abcdefghijk",
            message=panel_message,
            client=SimpleNamespace(user=SimpleNamespace(id="bot-1")),
            response=SimpleNamespace(is_done=lambda: False, defer=AsyncMock()),
            data={},
        )
        result = await self.runtime.refresh_live_panel(interaction)
        self.assertEqual(result["status"], "LIVE_PANEL_REFRESHED")
        self.assertEqual(panel_message.edits[0]["embed"].fields[0]["value"], "🟡 AKAN BERMULA")
        interaction.response.defer.assert_awaited_once()

    async def test_command_registration_matches_node_slash_and_prefix_names(self):
        bot = FakeBot()
        runtime = register_youtube_commands(
            bot,
            FakeBridge,
            self.ytdlp,
            logging.getLogger("test.youtube.registration"),
            discord_module=FakeDiscord,
        )
        self.assertIs(runtime.ytdlp, self.ytdlp)
        self.assertIn("yt", bot.bridge_commands)
        self.assertNotIn("yt", bot.prefix_commands)
        self.assertIn("youtube", bot.prefix_commands)

        channel = FakeChannel()
        slash_context = FakeContext(channel, is_app=True)
        await bot.bridge_commands["yt"](slash_context, "https://youtu.be/abcdefghijk")
        slash_context.defer.assert_awaited_once_with(ephemeral=True)
        self.assertEqual(len(channel.payloads), 2)
        self.assertEqual(slash_context.response_calls[0][1]["ephemeral"], True)

        bridge_prefix_channel = FakeChannel()
        bridge_prefix_context = FakeContext(bridge_prefix_channel, is_app=False)
        await bot.bridge_commands["yt"](bridge_prefix_context, "https://youtu.be/abcdefghijk")
        bridge_prefix_context.defer.assert_not_awaited()
        self.assertEqual(len(bridge_prefix_channel.payloads), 2)
        self.assertFalse(bridge_prefix_context.response_calls[0][1].get("ephemeral", False))

        alias_channel = FakeChannel()
        alias_context = FakeContext(alias_channel)
        await bot.prefix_commands["youtube"](alias_context, link="https://youtu.be/abcdefghijk")
        self.assertEqual(len(alias_channel.payloads), 2)
        self.assertFalse(alias_context.response_calls[0][1].get("ephemeral", False))


if __name__ == "__main__":
    unittest.main()
