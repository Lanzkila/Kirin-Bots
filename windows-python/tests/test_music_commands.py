    def test_play_request_receipt_has_cancel_and_delete_controls(self):
        class FakeButton:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
                self.callback = None

        class FakeView:
            def __init__(self, *, timeout=None):
                self.timeout = timeout
                self.children = []
                self.stopped = False

            def add_item(self, item):
                self.children.append(item)

            def stop(self):
                self.stopped = True

        fake_discord = SimpleNamespace(
            ui=SimpleNamespace(Button=FakeButton, View=FakeView),
            ButtonStyle=SimpleNamespace(secondary="secondary", danger="danger"),
        )
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "title": "Track A",
                "requestId": "request-1",
                "requester": "user-1",
            },
            "playlist": None,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.request-controls"),
            discord_module=fake_discord,
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="user-1",
                voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Track A"))

        view = ctx.respond.await_args.kwargs["view"]
        self.assertEqual([item.label for item in view.children], ["Batal", "Padam"])
        self.assertEqual(view.timeout, 600)
        self.assertTrue(callable(view.children[0].callback))
        self.assertTrue(callable(view.children[1].callback))

    def test_request_cancel_button_is_limited_to_requester_or_message_moderator(self):
        class FakeButton:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
                self.callback = None

        class FakeView:
            def __init__(self, *, timeout=None):
                self.timeout = timeout
                self.children = []
                self.stopped = False

            def add_item(self, item):
                self.children.append(item)

            def stop(self):
                self.stopped = True

        fake_discord = SimpleNamespace(
            ui=SimpleNamespace(Button=FakeButton, View=FakeView),
            ButtonStyle=SimpleNamespace(secondary="secondary", danger="danger"),
        )
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "title": "Track A",
                "requestId": "request-1",
                "requester": "user-1",
            },
            "playlist": None,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.request-cancel"),
            discord_module=fake_discord,
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="user-1",
                voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )
        asyncio.run(command.callback(ctx, "Track A"))
        view = ctx.respond.await_args.kwargs["view"]

        async def invoke_cancel():
            response = SimpleNamespace(
                defer=AsyncMock(),
                send_message=AsyncMock(),
            )
            interaction = SimpleNamespace(
                guild=ctx.guild,
                user=SimpleNamespace(
                    id="intruder",
                    guild_permissions=SimpleNamespace(manage_messages=False),
                ),
                response=response,
                message=SimpleNamespace(edit=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await view.children[0].callback(interaction)
            return interaction

        interaction = asyncio.run(invoke_cancel())

        self.player.cancel_request.assert_not_awaited()
        interaction.response.send_message.assert_awaited_once()
        self.assertIn("Hanya pembuat request", interaction.response.send_message.await_args.args[0])

        async def invoke_requester_cancel():
            response = SimpleNamespace(
                defer=AsyncMock(),
                send_message=AsyncMock(),
            )
            message = SimpleNamespace(edit=AsyncMock())
            authorized = SimpleNamespace(
                guild=ctx.guild,
                user=SimpleNamespace(
                    id="user-1",
                    guild_permissions=SimpleNamespace(manage_messages=False),
                ),
                response=response,
                message=message,
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await view.children[0].callback(authorized)
            return authorized

        authorized = asyncio.run(invoke_requester_cancel())

        self.player.cancel_request.assert_awaited_once_with(ctx.guild, "request-1")
        authorized.response.defer.assert_awaited_once_with(ephemeral=True)
        authorized.message.edit.assert_awaited_once()
        self.assertIn("Request dibatalkan", authorized.message.edit.await_args.kwargs["content"])
        self.assertTrue(view.stopped)

    def test_request_rejects_users_outside_voice(self):
        command = next(item for item in self.bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(id="user-1", voice=None),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Track A"))

        self.player.request.assert_not_awaited()
        ctx.respond.assert_awaited_once()
        self.assertIn("voice channel", ctx.respond.await_args.args[0].lower())


if __name__ == "__main__":
    unittest.main()
    def test_play_request_receipt_has_cancel_and_delete_controls(self):
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "title": "Track A",
                "url": "https://example.test/track-a",
                "author": "Artist",
                "duration": 180,
                "requestId": "request-1",
                "requester": "12345678901234567",
            },
            "playlist": None,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.request-controls"),
            discord_module=fake_discord_module(),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="12345678901234567",
                voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Track A"))

        view = ctx.respond.await_args.kwargs["view"]
        controls = receipt_controls(view)
        self.assertEqual([item.label for item in controls], ["Batal", "Padam"])
        self.assertEqual(view.timeout, 600)
        self.assertTrue(callable(controls[0].callback))
        self.assertTrue(callable(controls[1].callback))
        self.assertIn("Added to Queue", receipt_text(view))
        self.assertIn("QUEUE POSITION", receipt_text(view))

    def test_now_playing_receipt_uses_dedicated_v2_layout(self):
        bot = FakeBot()
        track = {
            "title": "Now Playing Track",
            "url": "https://example.test/playing",
            "thumbnail": "https://example.test/cover.jpg",
            "author": "Artist",
            "source": "YouTube",
            "duration": 210,
            "requestId": "playing-request",
            "requester": "12345678901234567",
        }
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": track,
            "playlist": None,
        })
        self.queue.snapshot = AsyncMock(return_value={
            "current": dict(track),
            "queue": [],
            "history": [],
            "volume": 70,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.now-playing-receipt"),
            discord_module=fake_discord_module(),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="12345678901234567",
                voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Now Playing Track"))

        view = ctx.respond.await_args.kwargs["view"]
        content = receipt_text(view)
        self.assertIn("NOW PLAYING • 🟢 PLAYING", content)
        self.assertIn("Now Playing Track", content)
        self.assertIn("Buka lagu asal", content)
        self.assertIn("REQUESTED BY", content)
        self.assertIn("KIRIN MUSIC PLAYER", content)
        section = next(
            item for item in receipt_container(view).items
            if isinstance(item, FakeSection)
        )
        self.assertEqual(section.accessory.url, "https://example.test/cover.jpg")
        self.assertEqual([item.label for item in receipt_controls(view)], ["Batal", "Padam"])

    def test_search_selection_is_components_v2_and_replaces_receipt_message(self):
        bot = FakeBot()
        tracks = [{
            "title": "Search Result",
            "url": "https://example.test/search-result",
            "author": "Artist",
            "duration": 150,
        }]
        self.player.request = AsyncMock(return_value={"kind": "select", "tracks": tracks})
        self.player.enqueue_tracks = AsyncMock(return_value=[{
            **tracks[0],
            "requestId": "search-request",
            "requester": "12345678901234567",
        }])
        discord = fake_discord_module()
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.search-receipt"),
            discord_module=discord,
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        member = SimpleNamespace(
            id="12345678901234567",
            voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
        )
        ctx = SimpleNamespace(
            is_app=True,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=member,
            user=member,
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Search Result"))

        search_view = ctx.respond.await_args.kwargs["view"]
        self.assertIn("Music Search • Pilih Lagu", receipt_text(search_view))
        select = next(
            item
            for row in receipt_container(search_view).items
            if isinstance(row, FakeActionRow)
            for item in row.children
            if isinstance(item, FakeSelect)
        )
        select.values = ["0"]
        interaction = SimpleNamespace(
            guild=ctx.guild,
            user=member,
            channel=ctx.channel,
            response=SimpleNamespace(defer=AsyncMock()),
            message=SimpleNamespace(edit=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )

        asyncio.run(select.callback(interaction))

        interaction.response.defer.assert_awaited_once_with()
        interaction.message.edit.assert_awaited_once()
        edit_payload = interaction.message.edit.await_args.kwargs
        self.assertIsNone(edit_payload["content"])
        self.assertEqual(edit_payload["embeds"], [])
        self.assertIn("Added to Queue", receipt_text(edit_payload["view"]))
        self.assertTrue(search_view.stopped)

    def test_request_cancel_is_owner_guarded_and_updates_v2_receipt(self):
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "title": "Track A",
                "url": "https://example.test/track-a",
                "author": "Artist",
                "duration": 180,
                "requestId": "request-1",
                "requester": "12345678901234567",
            },
            "playlist": None,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.request-cancel"),
            discord_module=fake_discord_module(),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        owner = SimpleNamespace(
            id="12345678901234567",
            voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
        )
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=owner,
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )
        asyncio.run(command.callback(ctx, "Track A"))
        view = ctx.respond.await_args.kwargs["view"]
        controls = receipt_controls(view)

        async def run_intruder():
            response = SimpleNamespace(
                defer=AsyncMock(),
                send_message=AsyncMock(),
            )
            interaction = SimpleNamespace(
                guild=ctx.guild,
                user=SimpleNamespace(
                    id="intruder",
                    guild_permissions=SimpleNamespace(manage_messages=False),
                ),
                response=response,
                message=SimpleNamespace(edit=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await controls[0].callback(interaction)
            return interaction

        intruder = asyncio.run(run_intruder())
        self.player.cancel_request.assert_not_awaited()
        intruder.response.send_message.assert_awaited_once()
        self.assertIn("Hanya pembuat request", intruder.response.send_message.await_args.args[0])

        async def run_owner():
            response = SimpleNamespace(
                defer=AsyncMock(),
                send_message=AsyncMock(),
            )
            message = SimpleNamespace(edit=AsyncMock())
            interaction = SimpleNamespace(
                guild=ctx.guild,
                user=owner,
                response=response,
                message=message,
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await controls[0].callback(interaction)
            return interaction

        authorized = asyncio.run(run_owner())
        self.player.cancel_request.assert_awaited_once_with(ctx.guild, "request-1")
        authorized.response.defer.assert_awaited_once_with(ephemeral=True)
        authorized.message.edit.assert_awaited_once()
        updated_view = authorized.message.edit.await_args.kwargs["view"]
        updated_controls = receipt_controls(updated_view)
        self.assertIn("Request Dibatalkan", receipt_text(updated_view))
        self.assertTrue(updated_controls[0].disabled)
        self.assertFalse(updated_controls[1].disabled)
        self.assertTrue(view.stopped)

    def test_request_rejects_users_outside_voice(self):
        command = next(item for item in self.bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(id="user-1", voice=None),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Track A"))

        self.player.request.assert_not_awaited()
        ctx.respond.assert_awaited_once()
        self.assertIn("voice channel", ctx.respond.await_args.args[0].lower())


if __name__ == "__main__":
    unittest.main()
