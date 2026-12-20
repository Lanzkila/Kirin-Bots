# 📋 Kirin-Bots Windows Python Auto Changelog

> Automatically generated from Git history by **Kirin-Bots Windows Python Changelog**.

_Period: **20 Nov 2026 — 20 Dec 2026** (rolling one-month window)_

_Generated: 20 Dec 2026 • 11:42 MYT_

## 20 Dec 2026 • 11:42 MYT — `d2ff82a`

**feat(windows-python): register Social runtime with Gateway**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/d2ff82a74308c6b2399974e464a22ea067a672b2)

- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`

## 20 Dec 2026 • 11:41 MYT — `ab6b70e`

**feat(windows-python): implement Social feed polling and commands**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ab6b70e6941b56a7f2eaa341024e44a8b13aea73)

- ➕ Added: `windows-python/src/runtime/social_integrations.py`
- ➕ Added: `windows-python/tests/test_social_integrations.py`

## 20 Dec 2026 • 11:40 MYT — `4e284c1`

**feat(windows-python): add secret-safe Twitch credentials**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/4e284c15587993ea7107ea09a94157df1774e75c)

- ✏️ Updated: `windows-python/src/config.py`

## 20 Dec 2026 • 11:39 MYT — `ee66c72`

**test(windows-python): cover social feeds and notification history**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ee66c724237b4f87c7a7baa4adc3338b702e72fe)

- ➕ Added: `windows-python/tests/test_social_services.py`

## 20 Dec 2026 • 11:38 MYT — `9d211a6`

**feat(windows-python): add social feed service and history store**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9d211a617724c7ded8956266cf65fde3dbb3df65)

- ➕ Added: `windows-python/src/services/social_sources.py`
- ➕ Added: `windows-python/src/storage/notification_feed_store.py`

## 20 Dec 2026 • 11:36 MYT — `948b02e`

**docs(windows-python): document AniList and MAL integration**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/948b02e5e8e6112c3f322c5388034321c3725d55)

- ✏️ Updated: `windows-python/README.md`
- ➕ Added: `windows-python/docs/anilist-mal-runtime.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`

## 20 Dec 2026 • 11:35 MYT — `cbaa845`

**fix(windows-python): normalize AniList embed colours and schedule dates**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/cbaa84500f1521682f13771d8f86ba9fe572220f)

- ✏️ Updated: `windows-python/src/runtime/anime_integrations.py`
- ✏️ Updated: `windows-python/tests/test_anime_integrations.py`

## 20 Dec 2026 • 11:34 MYT — `4088030`

**feat(windows-python): port AniList discovery commands**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/408803007e3382985fdd04237e9f1451ac2a0b3c)

- ✏️ Updated: `windows-python/src/runtime/anime_integrations.py`
- ✏️ Updated: `windows-python/tests/test_anime_integrations.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`

## 20 Dec 2026 • 11:33 MYT — `0db5cd5`

**feat(windows-python): add AniList discovery API methods**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/0db5cd5055c0de11243388ea584f4f10f251d230)

- ✏️ Updated: `windows-python/src/services/anilist.py`
- ✏️ Updated: `windows-python/tests/test_anime_services.py`

## 20 Dec 2026 • 11:32 MYT — `082a331`

**fix(windows-python): isolate AniList and MAL feed polling failures**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/082a331f3f034534ecefb2abf79ecddf46589c05)

- ✏️ Updated: `windows-python/src/runtime/anime_integrations.py`
- ✏️ Updated: `windows-python/tests/test_anime_integrations.py`
- ✏️ Updated: `windows-python/tests/test_anime_services.py`

## 20 Dec 2026 • 11:31 MYT — `ddc7d30`

**test(windows-python): harden AniList and MAL feed contracts**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ddc7d30a26146fb61799fe0ad1a522751f4313c6)

- ✏️ Updated: `windows-python/src/runtime/anime_integrations.py`
- ✏️ Updated: `windows-python/src/services/mal_news.py`
- ✏️ Updated: `windows-python/tests/test_anime_integrations.py`
- ➕ Added: `windows-python/tests/test_anime_services.py`

## 20 Dec 2026 • 11:30 MYT — `f1a59f4`

**feat(windows-python): wire AniList and MAL into Discord lifecycle**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f1a59f4806f02e8a8a3d3959048a6d380353e2b3)

- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`

## 20 Dec 2026 • 11:30 MYT — `3f13fdf`

**feat(windows-python): implement AniList and MAL feed runtime**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3f13fdff5dbd8761c2f11bfaacf886ff6ecbfb31)

- ➕ Added: `windows-python/src/runtime/anime_integrations.py`
- ➕ Added: `windows-python/tests/test_anime_integrations.py`

## 20 Dec 2026 • 11:27 MYT — `993f69f`

**feat(windows-python): add AniList and MAL feed clients**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/993f69f5bf8240850e81dee1460c437039c28a20)

- ➕ Added: `windows-python/src/services/anilist.py`
- ➕ Added: `windows-python/src/services/mal_news.py`

## 20 Dec 2026 • 11:25 MYT — `b336d8c`

**fix(windows-python): make MPCHC path resolution testable**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/b336d8c530e760d3eb6823dfe2368277b650e784)

- ✏️ Updated: `windows-python/src/config.py`
- ✏️ Updated: `windows-python/tests/test_config.py`

## 20 Dec 2026 • 11:25 MYT — `94cfbdf`

**fix(windows-python): resolve yt-dlp and FFmpeg from D MPCHC**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/94cfbdf11ac0392c2848f6edea07592c22bdc2c6)

- ✏️ Updated: `windows-python/.env.example`
- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/src/config.py`
- ➕ Added: `windows-python/tests/test_config.py`

## 20 Dec 2026 • 11:15 MYT — `d130eff`

**feat(windows-python): add Music request moderation controls**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/d130eff09c6d5729d903fe5c01c80d3f54937996)

- ✏️ Updated: `windows-python/docs/music-runtime.md`
- ✏️ Updated: `windows-python/src/runtime/music_commands.py`
- ✏️ Updated: `windows-python/src/runtime/music_player.py`
- ✏️ Updated: `windows-python/tests/test_music_commands.py`
- ✏️ Updated: `windows-python/tests/test_music_player.py`

## 20 Dec 2026 • 11:13 MYT — `61c49dc`

**fix(windows-python): keep Music panel render state in sync**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/61c49dc4dc0f7f4a9f0a9dc9549b7bcf2836c266)

- ✏️ Updated: `windows-python/src/runtime/music_panel.py`
- ✏️ Updated: `windows-python/tests/test_music_panel.py`

## 20 Dec 2026 • 11:11 MYT — `44a4dd7`

**docs(windows-python): document Music command surface**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/44a4dd7b46a2006a9835aad18f836447323460f9)

- ➕ Added: `windows-python/docs/music-runtime.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/src/runtime/music_commands.py`

## 20 Dec 2026 • 11:09 MYT — `0751a87`

**fix(windows-python): harden Music settings and complete commands**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/0751a87db0357e8ddf8446df2ff19889faac265a)

- ✏️ Updated: `windows-python/src/runtime/music_commands.py`
- ✏️ Updated: `windows-python/src/runtime/music_player.py`
- ✏️ Updated: `windows-python/src/storage/music_store.py`
- ✏️ Updated: `windows-python/tests/test_music_store.py`

## 20 Dec 2026 • 11:08 MYT — `a384fb0`

**feat(windows-python): complete major Music feature port**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/a384fb0018d7b96784b465605b7b9dc21b85a85f)

- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/src/runtime/audio_source.py`
- ✏️ Updated: `windows-python/src/runtime/music_commands.py`
- ✏️ Updated: `windows-python/src/runtime/music_panel.py`
- ✏️ Updated: `windows-python/src/runtime/music_player.py`
- ✏️ Updated: `windows-python/src/storage/music_store.py`
- ✏️ Updated: `windows-python/tests/test_audio_source.py`
- ✏️ Updated: `windows-python/tests/test_music_commands.py`
- ✏️ Updated: `windows-python/tests/test_music_panel.py`
- ✏️ Updated: `windows-python/tests/test_music_player.py`
- ➕ Added: `windows-python/tests/test_music_store.py`

## 20 Dec 2026 • 06:10 MYT — `f00dadb`

**test(windows-python): stabilize session restore position assertion**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f00dadb0451ab4f9ccc7299f4edcdd20e4f2de4a)

- ✏️ Updated: `windows-python/tests/test_music_player.py`

## 20 Dec 2026 • 06:08 MYT — `69539ce`

**docs(windows-python): record music runtime implementation**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/69539cec42d4bd07aaa66ab62d5cc09d6e9fd1c0)

- ✏️ Updated: `windows-python/docs/roadmap.txt`

## 20 Dec 2026 • 06:06 MYT — `f5b3e6e`

**fix(windows-python): test safe music panel publishing**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f5b3e6e26f3a7a0197bd39567e0eb249ef061b97)

- ✏️ Updated: `windows-python/src/runtime/music_panel.py`
- ✏️ Updated: `windows-python/tests/test_music_panel.py`

## 20 Dec 2026 • 06:05 MYT — `3c658dc`

**fix(windows-python): resolve saved voice channel during recovery**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3c658dca5d431026cb860ba47b9551a26091142f)

- ✏️ Updated: `windows-python/src/runtime/music_player.py`

## 20 Dec 2026 • 06:03 MYT — `4929889`

**feat(windows-python): complete interactive music runtime**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/4929889cba766ff8d59d4177ac716cf1851db401)

- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/src/runtime/music_commands.py`
- ➕ Added: `windows-python/src/runtime/music_panel.py`
- ✏️ Updated: `windows-python/src/runtime/music_player.py`
- ✏️ Updated: `windows-python/src/runtime/music_queue.py`
- ➕ Added: `windows-python/tests/test_music_panel.py`
- ✏️ Updated: `windows-python/tests/test_music_player.py`
- ✏️ Updated: `windows-python/tests/test_music_queue.py`

## 20 Dec 2026 • 05:54 MYT — `c0a8ab5`

**test(windows-python): allow playback position clock drift**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c0a8ab5caded90bba1b93e2e30c03c58ec105141)

- ✏️ Updated: `windows-python/tests/test_music_player.py`

## 20 Dec 2026 • 05:53 MYT — `8d77b22`

**feat(windows-python): add music recovery and lyrics runtime**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8d77b22a93299d292bc894bffa08f81f0b850029)

- ✏️ Updated: `windows-python/src/runtime/music_player.py`
- ✏️ Updated: `windows-python/src/runtime/music_queue.py`
- ➕ Added: `windows-python/src/services/music_lyrics.py`
- ➕ Added: `windows-python/tests/test_music_lyrics_service.py`
- ✏️ Updated: `windows-python/tests/test_music_player.py`
- ✏️ Updated: `windows-python/tests/test_music_queue.py`

## 20 Dec 2026 • 05:47 MYT — `26da0d9`

**docs(windows-python): prioritize complete major feature families**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/26da0d9252bdb9947a171d9094228ab0b97dee23)

- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`

## 20 Dec 2026 • 05:42 MYT — `fba05f1`

**docs(windows-python): track music autoplay completion**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/fba05f17066c3ccbc22d0b4fca4646ed8e333c1e)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`

## 20 Dec 2026 • 05:42 MYT — `42ac5a0`

**test(windows-python): cover autoplay flow and races**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/42ac5a087bbfb8538f4ef3af0f16bdce9db78ecc)

- ✏️ Updated: `windows-python/tests/test_music_commands.py`
- ✏️ Updated: `windows-python/tests/test_music_player.py`
- ✏️ Updated: `windows-python/tests/test_music_queue.py`

## 20 Dec 2026 • 05:41 MYT — `3530df3`

**feat(windows-python): add queue autoplay runtime**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3530df3abf17157d48b457ca94f77d0a2183e9e3)

- ✏️ Updated: `windows-python/src/runtime/music_commands.py`
- ✏️ Updated: `windows-python/src/runtime/music_player.py`
- ✏️ Updated: `windows-python/src/runtime/music_queue.py`

## 20 Dec 2026 • 05:02 MYT — `381b4f5`

**fix(windows-python): harden notification queue cleanup and fairness**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/381b4f516b67e7895b76a1202e01bbf0f6c88366)

- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/src/runtime/notifications.py`
- ✏️ Updated: `windows-python/src/storage/notification_store.py`
- ✏️ Updated: `windows-python/tests/test_notification_runtime.py`
- ✏️ Updated: `windows-python/tests/test_notification_store.py`

## 20 Dec 2026 • 05:00 MYT — `a4e16c5`

**fix(windows-python): defer slow notification commands**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/a4e16c5f513ffe926f4be519695d70f60635439f)

- ✏️ Updated: `windows-python/src/runtime/notifications.py`
- ✏️ Updated: `windows-python/tests/test_notification_runtime.py`

## 20 Dec 2026 • 04:59 MYT — `13a3e70`

**style(windows-python): clean notification imports**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/13a3e70d2a7c2fd32474b8ba5f4e1520e7faf15d)

- ✏️ Updated: `windows-python/src/runtime/notifications.py`
- ✏️ Updated: `windows-python/tests/test_notification_runtime.py`

## 20 Dec 2026 • 04:58 MYT — `8d3d261`

**fix(windows-python): harden notification health and file bounds**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8d3d261bacbaff76bc787453b345381cf6368989)

- ✏️ Updated: `windows-python/src/runtime/notifications.py`
- ✏️ Updated: `windows-python/tests/test_notification_runtime.py`

## 20 Dec 2026 • 04:57 MYT — `ff83c1b`

**fix(windows-python): include timezone database on Windows**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ff83c1b8fca4de57b602989745425317820a9595)

- ✏️ Updated: `windows-python/pyproject.toml`
- ✏️ Updated: `windows-python/tests/test_notification_runtime.py`

## 20 Dec 2026 • 04:56 MYT — `bff5ce7`

**docs(windows-python): document notification center port**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/bff5ce77bea8c66104cc6a0fa39d0036d6b0a5f6)

- ✏️ Updated: `windows-python/.env.example`
- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`

## 20 Dec 2026 • 04:55 MYT — `5cfd102`

**test(windows-python): cover notification queue and runtime**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/5cfd10245f036ef19df5e28212514020a56b4edd)

- ➕ Added: `windows-python/tests/test_notification_policy.py`
- ➕ Added: `windows-python/tests/test_notification_runtime.py`
- ➕ Added: `windows-python/tests/test_notification_store.py`

## 20 Dec 2026 • 04:54 MYT — `5830a7b`

**feat(windows-python): wire notification lifecycle and commands**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/5830a7bd00d89d5f32175b419acea4ff12aeea52)

- ✏️ Updated: `windows-python/src/config.py`
- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 04:53 MYT — `ccb4489`

**feat(windows-python): add Pycord notification runtime**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ccb4489a13cdcdd8c88ab604029b3708ff4c1c68)

- ➕ Added: `windows-python/src/runtime/notifications.py`

## 20 Dec 2026 • 04:52 MYT — `02c1e4b`

**feat(windows-python): add notification policy and persistent queue**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/02c1e4b956e0a6604c6b66b11f351ae85215e1fc)

- ➕ Added: `windows-python/src/core/notification_policy.py`
- ➕ Added: `windows-python/src/storage/notification_store.py`

## 20 Dec 2026 • 04:24 MYT — `1cc127f`

**test(windows-python): model hashable Discord member in voice tests**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/1cc127ff1bc832292126335819f3e15c1f7d9a4b)

- ✏️ Updated: `windows-python/tests/test_advanced_runtime.py`

## 20 Dec 2026 • 04:22 MYT — `d30c031`

**feat(windows-python): port Advanced leveling voice and reminders**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/d30c031ea5d2b5d07edfe049f150ba07b1fe55d4)

- ✏️ Updated: `windows-python/.env.example`
- ✏️ Updated: `windows-python/src/config.py`
- ➕ Added: `windows-python/src/runtime/advanced.py`
- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/src/storage/advanced_store.py`
- ➕ Added: `windows-python/tests/test_advanced_runtime.py`
- ✏️ Updated: `windows-python/tests/test_advanced_store.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 04:15 MYT — `7352b33`

**feat(windows-python): port Community moderation and AutoMod runtime**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/7352b332f54407273e8e44e77181c6a5cc26eac3)

- ➕ Added: `windows-python/src/runtime/community.py`
- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/src/storage/feature_store.py`
- ✏️ Updated: `windows-python/src/storage/json_store.py`
- ➕ Added: `windows-python/tests/test_community.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`
- ✏️ Updated: `windows-python/tests/test_persistent_stores.py`

## 20 Dec 2026 • 04:03 MYT — `83e25e9`

**test(windows-python): make restore rollback failure injection cross-platform**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/83e25e98b1ed74bc33b8b15a52906a4852c050a2)

- ✏️ Updated: `windows-python/tests/test_windows_backup_adapter.py`

## 20 Dec 2026 • 04:02 MYT — `4a141a0`

**test(windows-python): verify backup restore rollback transaction**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/4a141a0be4148ef5ff1d135484b65a5555b85aea)

- ✏️ Updated: `windows-python/tests/test_windows_backup_adapter.py`

## 20 Dec 2026 • 04:01 MYT — `c13db2b`

**test(windows-python): validate restored legacy backup stores**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c13db2bf0522b21fc6c2371dd050d0ec7df2b852)

- ✏️ Updated: `windows-python/tests/test_windows_backup_adapter.py`

## 20 Dec 2026 • 04:00 MYT — `9c8a97f`

**feat(windows-python): port Windows KirinBackup store adapter**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9c8a97f476cd861a2bb79607059f4fe1b69c6408)

- ✏️ Updated: `windows-python/src/backup/__init__.py`
- ➕ Added: `windows-python/src/backup/windows_adapter.py`
- ➕ Added: `windows-python/tests/test_windows_backup_adapter.py`

## 20 Dec 2026 • 03:56 MYT — `e0217a4`

**fix(windows-python): harden backup metadata validation**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/e0217a468a675672bfd2008da68a9d7c84665cc1)

- ✏️ Updated: `windows-python/src/backup/core.py`
- ✏️ Updated: `windows-python/src/backup/manifest.py`
- ✏️ Updated: `windows-python/src/backup/path_policy.py`
- ✏️ Updated: `windows-python/src/backup/registry.py`

## 20 Dec 2026 • 03:55 MYT — `72c5251`

**feat(windows-python): port portable KirinBackup archive core**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/72c52512c699cac5a95113741ce0fd2d4a6b9175)

- ➕ Added: `windows-python/src/backup/__init__.py`
- ➕ Added: `windows-python/src/backup/checksum.py`
- ➕ Added: `windows-python/src/backup/core.py`
- ➕ Added: `windows-python/src/backup/errors.py`
- ➕ Added: `windows-python/src/backup/manifest.py`
- ➕ Added: `windows-python/src/backup/path_policy.py`
- ➕ Added: `windows-python/src/backup/registry.py`
- ➕ Added: `windows-python/src/backup/zip_archive.py`
- ➕ Added: `windows-python/tests/test_backup_core.py`

## 20 Dec 2026 • 03:52 MYT — `e2d3a69`

**test(windows-python): align reconnect Presence snapshot with Node**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/e2d3a69b83d22cd57cb26270d8c3a82b453f2029)

- ✏️ Updated: `windows-python/tests/test_music_queue.py`

## 20 Dec 2026 • 03:51 MYT — `61f5c11`

**docs(windows-python): prioritize large feature family ports**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/61f5c113ad4bef34c2cb6f523bc739f2274f771b)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`

## 20 Dec 2026 • 03:50 MYT — `ce0d492`

**feat(windows-python): connect music commands to voice runtime**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ce0d492e066ca9b756a800aad25227a71e19b1fa)

- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ➕ Added: `windows-python/src/runtime/music_commands.py`
- ✏️ Updated: `windows-python/src/runtime/music_queue.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`
- ➕ Added: `windows-python/tests/test_music_commands.py`

## 20 Dec 2026 • 03:10 MYT — `cd2d5d6`

**feat(windows-python): add synchronous queue presence snapshot**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/cd2d5d6e4d825762c1d82e6105c22bd7f01036d7)

- ✏️ Updated: `windows-python/src/runtime/music_queue.py`
- ✏️ Updated: `windows-python/tests/test_music_queue.py`

## 20 Dec 2026 • 03:07 MYT — `e5cbd6d`

**test(windows-python): assert cleanup of stale extraction source**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/e5cbd6d754fc6c6f98b2ef7b4e61e5433911d9bf)

- ✏️ Updated: `windows-python/tests/test_music_player.py`

## 20 Dec 2026 • 03:05 MYT — `8f2ef11`

**fix(windows-python): stabilize voice callback tests and cleanup**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8f2ef11956f9f26ecec8658639ece91d6b117c9c)

- ✏️ Updated: `windows-python/src/runtime/music_player.py`
- ✏️ Updated: `windows-python/tests/test_music_player.py`

## 20 Dec 2026 • 03:02 MYT — `e1872b5`

**feat(windows-python): add per-guild Pycord voice controller**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/e1872b565e425c90026d195efe142f15940c7179)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/runtime/music_player.py`
- ➕ Added: `windows-python/tests/test_music_player.py`

## 20 Dec 2026 • 02:56 MYT — `d0bebc7`

**feat(windows-python): add Pycord FFmpeg Opus source factory**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/d0bebc7e2533c4b501886a2a31a925e29bd0e939)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/runtime/audio_source.py`
- ➕ Added: `windows-python/tests/test_audio_source.py`

## 20 Dec 2026 • 02:53 MYT — `b44681e`

**feat(windows-python): add yt-dlp search and audio URL extraction**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/b44681e78d0588550bce73e7310f31bbb19ba366)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/core/music_search.py`
- ✏️ Updated: `windows-python/src/services/yt_dlp.py`
- ➕ Added: `windows-python/tests/test_music_search.py`
- ➕ Added: `windows-python/tests/test_ytdlp_media.py`

## 20 Dec 2026 • 02:50 MYT — `2f4f67b`

**feat(windows-python): add concurrency-safe music queue core**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/2f4f67b815f65746ef659921dcec5d6fb351c0d9)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/runtime/music_queue.py`
- ➕ Added: `windows-python/tests/test_music_queue.py`

## 20 Dec 2026 • 02:38 MYT — `63a6e2a`

**test(windows-python): import Presence manager in Gateway test**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/63a6e2ad40db66077dc040af36e683e001e430bc)

- ✏️ Updated: `windows-python/tests/test_discord_client.py`

## 20 Dec 2026 • 02:36 MYT — `a5253fc`

**fix(windows-python): align manual presence and owner config**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/a5253fc1e2bd01bba74cfda77a422e8522f8d66c)

- ✏️ Updated: `windows-python/.env.example`
- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/src/config.py`
- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/src/runtime/presence.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:45 MYT — `53b42bb`

**fix(windows-python): type Pycord bridge options explicitly**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/53b42bb399daea2e3f613ce4e3c6f7d4fff707ca)

- ✏️ Updated: `windows-python/src/runtime/commands.py`

## 20 Dec 2026 • 01:44 MYT — `09e54c7`

**test(windows-python): cover bridge option registration**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/09e54c77a2d8fe68d0740c209d343f10617954f0)

- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/tests/test_runtime_commands.py`

## 20 Dec 2026 • 01:44 MYT — `77e318d`

**fix(windows-python): use BridgeOption for bridge subcommands**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/77e318da2bd9a2c34e30fe5724fc6d12221b39d0)

- ✏️ Updated: `windows-python/src/runtime/commands.py`
- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/tests/test_runtime_commands.py`

## 20 Dec 2026 • 01:43 MYT — `6efb015`

**fix(windows-python): return initialized Pycord bot from factory**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/6efb015e1a86a82df7122aa57f64c245bb684705)

- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`

## 20 Dec 2026 • 01:41 MYT — `810a67b`

**feat(windows-python): add shared ping prefix and presence commands**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/810a67b1c68157a116e6a00b61e3e7a020f90cb7)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/runtime/commands.py`
- ✏️ Updated: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/src/runtime/presence.py`
- ✏️ Updated: `windows-python/tests/test_discord_client.py`
- ➕ Added: `windows-python/tests/test_runtime_commands.py`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:35 MYT — `1d5c6c6`

**feat(windows-python): add initial Pycord Gateway adapter**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/1d5c6c62e8c9e4580e95159cc31ac3ef99afd877)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/pyproject.toml`
- ✏️ Updated: `windows-python/src/runtime/__init__.py`
- ➕ Added: `windows-python/src/runtime/__main__.py`
- ➕ Added: `windows-python/src/runtime/cli.py`
- ➕ Added: `windows-python/src/runtime/discord_client.py`
- ✏️ Updated: `windows-python/src/storage/advanced_store.py`
- ➕ Added: `windows-python/tests/test_advanced_store.py`
- ➕ Added: `windows-python/tests/test_discord_client.py`

## 20 Dec 2026 • 01:31 MYT — `4f2ffd1`

**build(windows-python): lock Pycord runtime and voice extras**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/4f2ffd14d6295668979f59227888b3094e16dc7f)

- ✏️ Updated: `windows-python/README.md`
- ➕ Added: `windows-python/docs/discord-stack.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/pyproject.toml`
- ➕ Added: `windows-python/tests/test_dependency_contract.py`

## 20 Dec 2026 • 01:28 MYT — `6a61bf9`

**test(windows-python): close joined JSON store worker handles**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/6a61bf9596b88c61424fe7a1e93f4763e31c470f)

- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:26 MYT — `89b9993`

**test(windows-python): isolate hosted Windows process worker test**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/89b9993f8016146435257161035f6a05cede2df2)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:23 MYT — `6e54546`

**test(windows-python): isolate Windows async cancellation edge**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/6e545467ded8340efc44e616fb51c0f304ff16bb)

- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/tests/test_anime_data.py`
- ✏️ Updated: `windows-python/tests/test_level_rewards.py`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:21 MYT — `fe6123e`

**fix(windows-python): preserve automod on empty patches**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/fe6123e02e82e0ce901b827b850157cde5921064)

- ✏️ Updated: `windows-python/src/storage/feature_store.py`
- ✏️ Updated: `windows-python/tests/test_persistent_stores.py`

## 20 Dec 2026 • 01:20 MYT — `f9e8773`

**test(windows-python): align AniList labels with source casing**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f9e87737ebd7fa3e10ae3abdd43c47710429d3fd)

- ✏️ Updated: `windows-python/tests/test_anime_data.py`

## 20 Dec 2026 • 01:20 MYT — `55d3342`

**feat(windows-python): port pure AniList data helpers**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/55d3342442c181623343658b4aeecec563a6b261)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/core/anime_data.py`
- ➕ Added: `windows-python/tests/test_anime_data.py`

## 20 Dec 2026 • 01:18 MYT — `c4425c2`

**test(windows-python): correct absolute tier xp threshold**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c4425c225dad0cca67b263687d2afc2511c55e4f)

- ✏️ Updated: `windows-python/tests/test_level_rewards.py`

## 20 Dec 2026 • 01:18 MYT — `72cce7b`

**feat(windows-python): port custom prefix parser**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/72cce7bf77a3aa177362e420f4a65ae372ddc527)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/core/prefix.py`
- ➕ Added: `windows-python/tests/test_prefix.py`

## 20 Dec 2026 • 01:17 MYT — `c7733c9`

**refactor(windows-python): simplify level tier lookup**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c7733c9b2b666c4255986924fb40265cd69a2991)

- ✏️ Updated: `windows-python/src/core/level_rewards.py`

## 20 Dec 2026 • 01:16 MYT — `c31429a`

**feat(windows-python): port pure level reward tier rules**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c31429a1e2ec60a5121ca57b276da03299a9c5de)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/core/level_rewards.py`
- ➕ Added: `windows-python/tests/test_level_rewards.py`

## 20 Dec 2026 • 01:16 MYT — `b3602ce`

**test(windows-python): await async worker cleanup on cancellation**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/b3602ce85fa184d63e50de8a3a2da7ecfb4554b8)

- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:14 MYT — `de70c57`

**test(windows-python): tighten lyrics fixtures and process notes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/de70c57a6cd5f4f723b4f19c5bc77cb641cade48)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/src/core/music_lyrics.py`
- ✏️ Updated: `windows-python/tests/test_music_lyrics.py`

## 20 Dec 2026 • 01:12 MYT — `1735e47`

**fix(windows-python): configure Windows job object API signatures**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/1735e47ae789610c9b6bf73ec7d73a7145ae36d2)

- ✏️ Updated: `windows-python/src/services/yt_dlp.py`

## 20 Dec 2026 • 01:12 MYT — `42330bc`

**fix(windows-python): manage yt-dlp process trees with job objects**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/42330bcaa0e55c0edb8feb3b4a5753f6e1b6296d)

- ✏️ Updated: `windows-python/src/services/yt_dlp.py`

## 20 Dec 2026 • 01:11 MYT — `8c17a0d`

**feat(windows-python): port pure lyrics matching core**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8c17a0d424894fa38e7d70341adc4fa9fe5860a0)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/core/music_lyrics.py`
- ➕ Added: `windows-python/tests/test_music_lyrics.py`

## 20 Dec 2026 • 01:08 MYT — `baec2b6`

**fix(windows-python): keep future imports first in tests**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/baec2b6f1f95b0af108fd3945b3caec4b1237996)

- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:08 MYT — `c15f876`

**feat(windows-python): port music color rules**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c15f87616daa9dc78eeddbfd2ff743ebfa4bd30f)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/core/music_colors.py`
- ➕ Added: `windows-python/tests/test_music_colors.py`

## 20 Dec 2026 • 01:07 MYT — `68bfac5`

**fix(windows-python): complete store tests and wheel checks**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/68bfac55dd3bff440dc302fd641ba6bdca1de158)

- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:06 MYT — `69517f4`

**feat(windows-python): port guild settings and warning store**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/69517f4f264615b21efd60aec82078509efa2926)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/src/storage/__init__.py`
- ➕ Added: `windows-python/src/storage/settings_warning_store.py`
- ✏️ Updated: `windows-python/tests/test_persistent_stores.py`

## 20 Dec 2026 • 01:05 MYT — `8c6c565`

**test(windows-python): stabilize subprocess fixtures across platforms**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8c6c565b80a76c51e34a81ea9aeb8f8a3bc1fe48)

- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:04 MYT — `1d6e319`

**fix(windows-python): import time in process worker tests**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/1d6e3194049adf2a99232a37c04688139c02000d)

- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:03 MYT — `ee13502`

**test(windows-python): isolate Windows async subprocess coverage**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ee135025bac1bff67d63cd5647d18e0646a89579)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 01:02 MYT — `efcb086`

**feat(windows-python): port advanced and feature stores**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/efcb086e6a7bb2a1c02c83e50ad6099913800125)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/src/storage/__init__.py`
- ➕ Added: `windows-python/src/storage/advanced_store.py`
- ➕ Added: `windows-python/src/storage/feature_store.py`
- ➕ Added: `windows-python/tests/test_persistent_stores.py`

## 20 Dec 2026 • 00:56 MYT — `5e6b453`

**fix(windows-python): isolate yt-dlp child process on Windows**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/5e6b453f5a8d801ef9eba68881ed37af18227ecc)

- ✏️ Updated: `windows-python/src/services/yt_dlp.py`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 00:52 MYT — `baf5119`

**docs(windows-python): document flattened source layout**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/baf5119794e7cfa8c02e55b129e7445eaea3e7f0)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 00:52 MYT — `9cf87ef`

**refactor(windows-python): flatten Python source root**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9cf87ef6899b60f4c599e0932b0c736d0c43051e)

- ✏️ Updated: `windows-python/pyproject.toml`
- 🔀 Renamed: `windows-python/src/kirin_bot/config.py → windows-python/src/config.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/core/__init__.py → windows-python/src/core/__init__.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/core/presence_policy.py → windows-python/src/core/presence_policy.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/core/youtube_playlist.py → windows-python/src/core/youtube_playlist.py`
- ➖ Deleted: `windows-python/src/kirin_bot/__init__.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/runtime/__init__.py → windows-python/src/runtime/__init__.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/runtime/presence.py → windows-python/src/runtime/presence.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/runtime_lock.py → windows-python/src/runtime_lock.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/services/__init__.py → windows-python/src/services/__init__.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/services/yt_dlp.py → windows-python/src/services/yt_dlp.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/storage/__init__.py → windows-python/src/storage/__init__.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/storage/json_store.py → windows-python/src/storage/json_store.py`
- 🔀 Renamed: `windows-python/src/kirin_bot/storage/music_store.py → windows-python/src/storage/music_store.py`
- ✏️ Updated: `windows-python/tests/test_presence_policy.py`
- ✏️ Updated: `windows-python/tests/test_runtime_services.py`
- ✏️ Updated: `windows-python/tests/test_youtube_playlist.py`

## 20 Dec 2026 • 00:47 MYT — `8e209d3`

**fix(windows-python): make yt-dlp process adapter Windows-safe**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8e209d354000e37fc3a7cc76a3a07fe36cb4ae6c)

- ✏️ Updated: `windows-python/src/kirin_bot/services/yt_dlp.py`

## 20 Dec 2026 • 00:42 MYT — `b96ba68`

**feat(windows-python): port music storage and runtime services**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/b96ba68dca0900c987e4f7da75b5bda80add1d23)

- ➕ Added: `windows-python/.env.example`
- ➕ Added: `windows-python/.gitignore`
- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/porting-matrix.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/src/kirin_bot/config.py`
- ➕ Added: `windows-python/src/kirin_bot/runtime/__init__.py`
- ➕ Added: `windows-python/src/kirin_bot/runtime/presence.py`
- ➕ Added: `windows-python/src/kirin_bot/runtime_lock.py`
- ➕ Added: `windows-python/src/kirin_bot/services/__init__.py`
- ➕ Added: `windows-python/src/kirin_bot/services/yt_dlp.py`
- ➕ Added: `windows-python/src/kirin_bot/storage/__init__.py`
- ➕ Added: `windows-python/src/kirin_bot/storage/json_store.py`
- ➕ Added: `windows-python/src/kirin_bot/storage/music_store.py`
- ➕ Added: `windows-python/tests/test_runtime_services.py`

## 20 Dec 2026 • 00:13 MYT — `0ef11ab`

**ci(windows-python): isolate Python CI and changelog automation**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/0ef11ab6b64bc3494207a15659029883c0f0ddc7)

- ✏️ Updated: `windows-python/README.md`
- ✏️ Updated: `windows-python/docs/roadmap.txt`

## 20 Dec 2026 • 00:09 MYT — `6645b4a`

**feat(windows-python): add isolated Python core port foundation**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/6645b4abe3df422490a6911f009e740a4da2919c)

- ➕ Added: `windows-python/README.md`
- ➕ Added: `windows-python/docs/porting-matrix.md`
- ➕ Added: `windows-python/docs/roadmap.txt`
- ➕ Added: `windows-python/pyproject.toml`
- ➕ Added: `windows-python/src/kirin_bot/__init__.py`
- ➕ Added: `windows-python/src/kirin_bot/core/__init__.py`
- ➕ Added: `windows-python/src/kirin_bot/core/presence_policy.py`
- ➕ Added: `windows-python/src/kirin_bot/core/youtube_playlist.py`
- ➕ Added: `windows-python/tests/test_presence_policy.py`
- ➕ Added: `windows-python/tests/test_youtube_playlist.py`

---

_This file is refreshed when windows-python/ changes are pushed or when this workflow is run manually. Commits older than one month roll out of the generated history._
