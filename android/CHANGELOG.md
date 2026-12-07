# 📋 Kirin-Bots Android Auto Changelog

> Automatically generated from Git history by **Kirin-Bots Android Changelog**.

_Period: **07 Nov 2026 — 07 Dec 2026** (rolling one-month window)_

_Generated: 07 Dec 2026 • 21:54 MYT_

## 07 Dec 2026 • 21:54 MYT — `ab30373`

**fix(android): show queued Telegram media notifications**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ab303730f1a0063cd508a28163576bc18501f284)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/TelegramBridgePort.kt`

## 07 Dec 2026 • 21:52 MYT — `018aa4e`

**release: bump Windows and Android notification inbox versions**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/018aa4e0edac803b6e80b67cb47fcebff97a5693)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/UnifiedNotificationDataStore.kt`
- ✏️ Updated: `android/buildsrc/version.kt`
- ✏️ Updated: `android/docs/roadmap.txt`
- ➕ Added: `android/release notes/0.3.13.md`

## 07 Dec 2026 • 21:49 MYT — `019ae53`

**feat(android): add unified social notifications screen**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/019ae5309cde51c24786865c22a4c70dac45c9a4)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`
- ➕ Added: `android/app/src/main/java/com/lanzkila/kirinbots/ui/NotificationFeedPage.kt`

## 07 Dec 2026 • 21:45 MYT — `488e01b`

**feat(android): persist unified social notification events**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/488e01b6816e07114916ee1a1a4c7bf2f1afd348)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/SocialFeedPort.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/TelegramBridgePort.kt`
- ➕ Added: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/UnifiedNotificationDataStore.kt`
- ➕ Added: `android/app/src/test/java/com/lanzkila/kirinbots/runtime/UnifiedNotificationPolicyTest.kt`

## 07 Dec 2026 • 21:40 MYT — `70451ea`

**feat(notifications): persist social and Telegram events**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/70451eaa5f97a28ce02db974d1ece1df83b2d173)

- ✏️ Updated: `android/docs/roadmap.txt`

## 02 Dec 2026 • 00:49 MYT — `7e25ee4`

**fix(android): skip optional twolame native extension**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/7e25ee412bfcc48e485dc7dde89cfa67326d5a3d)

- ✏️ Updated: `android/release notes/0.3.12.md`
- ✏️ Updated: `android/tools/build-ffmpeg-android.sh`

## 02 Dec 2026 • 00:14 MYT — `0b8c458`

**fix(android): skip optional soxr native extension**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/0b8c458e8d2689a0ae6c7d4b41eaa0ad06ae804c)

- ✏️ Updated: `android/release notes/0.3.12.md`
- ✏️ Updated: `android/tools/build-ffmpeg-android.sh`

## 01 Dec 2026 • 23:54 MYT — `3ca65cf`

**fix(android): skip optional snappy in FFmpegKit build**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3ca65cf585545862a43a223468819ae61910ee56)

- ✏️ Updated: `android/release notes/0.3.12.md`
- ✏️ Updated: `android/tools/build-ffmpeg-android.sh`

## 01 Dec 2026 • 23:52 MYT — `db706ab`

**fix(android): keep publisher image and optional action links**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/db706ab19df4ffdb554d653d0218550efd6b7044)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/ContentPublisherCommandPort.kt`

## 01 Dec 2026 • 23:51 MYT — `9c008bd`

**feat(android): add adult and l4d2 publishers**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9c008bdbce49641bd7e2f4bbf64bb201185c5244)

- ➕ Added: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/ContentPublisherCommandPort.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/DiscordBotRuntime.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`
- ✏️ Updated: `android/buildsrc/version.kt`
- ➕ Added: `android/release notes/0.3.12.md`

## 01 Dec 2026 • 19:25 MYT — `bbc8b89`

**feat(android): add five ABI APK variants**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/bbc8b89c6d7ba036625a2b82e96423f235afd806)

- ✏️ Updated: `android/.gitignore`
- ✏️ Updated: `android/README.md`
- ✏️ Updated: `android/app/build.gradle.kts`
- ✏️ Updated: `android/buildsrc/version.kt`
- ✏️ Updated: `android/fastlane/Fastfile`
- ➕ Added: `android/release notes/0.3.11.md`
- ✏️ Updated: `android/tools/build-dave-android.sh`
- ➕ Added: `android/tools/build-ffmpeg-android.sh`

## 29 Nov 2026 • 16:59 MYT — `aec9d75`

**fix(android): repair MAL News sync compilation**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/aec9d75dbb079b3254324abbb97be0cba2b3676f)

- ✏️ Updated: `android/README.md`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsPort.kt`
- ✏️ Updated: `android/buildsrc/version.kt`
- ➕ Added: `android/release notes/0.3.10.md`

## 29 Nov 2026 • 16:21 MYT — `b2f80fb`

**feat(sync): synchronize Windows and Android bot data**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/b2f80fbf5180692ee41e92193afb1244e0b00bd6)

- ✏️ Updated: `android/README.md`
- ➕ Added: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/CrossPlatformSyncPort.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/DiscordBotRuntime.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsPort.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsSyncClient.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/ServerConfigTransferStore.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/TelegramBridgeDataStore.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerViewModel.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/MalNewsSyncSettingsPage.kt`
- ✏️ Updated: `android/buildsrc/version.kt`
- ➕ Added: `android/release notes/0.3.9.md`

## 29 Nov 2026 • 11:54 MYT — `5153cb9`

**fix(android): avoid sync toggle setter clash**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/5153cb9cd6fc9373ad83248578e84bdef0a165c7)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerViewModel.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/MalNewsSyncSettingsPage.kt`

## 29 Nov 2026 • 11:38 MYT — `68fb326`

**fix(android): handle missing sync endpoint safely**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/68fb326c2ce45ae81c720eb1f8b3e8e11ef2d021)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsSyncClient.kt`

## 29 Nov 2026 • 11:37 MYT — `d8e3801`

**fix(sync): preserve merged state across sync passes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/d8e3801add11c75e7dce630cafd1d4af5186ccdd)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsSyncClient.kt`

## 29 Nov 2026 • 11:36 MYT — `4893226`

**fix(sync): merge only changed MAL News settings**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/48932266f0e584fe71389bbcd5dbb0defe3e50d4)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsDataStore.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsSyncClient.kt`

## 29 Nov 2026 • 11:31 MYT — `08d6333`

**feat(sync): add shared MAL News storage across platforms**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/08d63333b8dee65291bb57c05b1ea0746b371281)

- ✏️ Updated: `android/README.md`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/DiscordBotRuntime.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsDataStore.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsPort.kt`
- ➕ Added: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsSyncClient.kt`
- ➕ Added: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MalNewsSyncConfigStore.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerViewModel.kt`
- ➕ Added: `android/app/src/main/java/com/lanzkila/kirinbots/ui/MalNewsSyncSettingsPage.kt`
- ✏️ Updated: `android/buildsrc/version.kt`
- ➕ Added: `android/release notes/0.3.8.md`

## 29 Nov 2026 • 07:57 MYT — `a261397`

**fix(android): correct nullable leaderboard button owner parsing**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/a2613972cbae77ad420d63d8dd4639335d59dbb4)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/LevelingCommandPort.kt`

## 29 Nov 2026 • 07:56 MYT — `ebea074`

**release(android): build Kirin Bots 0.3.7 XP rank canvas APKs**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ebea07402ba86704db8f2088ddc651f9b97215e1)

- ✏️ Updated: `android/release notes/0.3.7.md`

## 29 Nov 2026 • 07:56 MYT — `9be9571`

**chore(android): bump Kirin Bots to 0.3.7**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9be9571adf6a4f92b439abeda4ba8a6aeb68d8ac)

- ✏️ Updated: `android/buildsrc/version.kt`

## 29 Nov 2026 • 07:56 MYT — `9009417`

**docs(android): add 0.3.7 XP rank canvas release notes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/90094173772da65308747afc080c3d34b144617e)

- ➕ Added: `android/release notes/0.3.7.md`

## 29 Nov 2026 • 07:55 MYT — `c29c8ca`

**fix(android): keep Discord default avatars on XP cards**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c29c8ca6c7171a2e35178161ea3cebd11e301acb)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/LevelingCommandPort.kt`

## 29 Nov 2026 • 07:53 MYT — `61e9f4e`

**feat(android): finish rank leaderboard canvas parity**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/61e9f4e00970dba9e65f2a4dd74e6f3bf751dd7e)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/RankCardRenderer.kt`

## 29 Nov 2026 • 07:52 MYT — `378b999`

**feat(android): complete rank card and XP canvas actions**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/378b9990cd83c2d4daad078ce6bdbf6c45261e79)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/LevelingCommandPort.kt`

## 29 Nov 2026 • 07:50 MYT — `3cd49c3`

**feat(android): match Windows XP rank card canvas design**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3cd49c36bd52d3eac0c7f1b925c7fa3badedb48e)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/RankCardRenderer.kt`

## 29 Nov 2026 • 04:48 MYT — `d821230`

**release(android): rebuild 0.3.6 with final Android fixes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/d821230e9abf37c6ca88846e8e9a513be557c7b7)

- ✏️ Updated: `android/release notes/0.3.6.md`

## 29 Nov 2026 • 04:48 MYT — `4003b4d`

**fix(android): allow stopping bot after Gateway errors**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/4003b4d62ec555bf2974be744fca4fe05b41924e)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 29 Nov 2026 • 04:48 MYT — `c563c04`

**fix(android): stop foreground service after fatal Gateway errors**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c563c040604e8a17fbf9eea2804d396cef1090c1)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/BotForegroundService.kt`

## 29 Nov 2026 • 04:48 MYT — `b8fbc09`

**docs(android): record fatal Gateway shutdown behavior**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/b8fbc090c6355637429adc45ef1f769e93256230)

- ✏️ Updated: `android/release notes/0.3.6.md`

## 29 Nov 2026 • 04:44 MYT — `0464b94`

**fix(android): guard service callbacks during shutdown**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/0464b942b574b2c022bf00c5fbe8b8ac0b9bc40f)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/BotForegroundService.kt`

## 29 Nov 2026 • 04:44 MYT — `f95ea33`

**fix(android): suppress runtime notifications after bot OFF**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f95ea339f2ea6c090918ba7f27321b25459085b8)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/BotForegroundService.kt`

## 29 Nov 2026 • 04:44 MYT — `582ad0f`

**fix(android): restore command category focus auto-scroll**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/582ad0f45552aeb396ae0c2cbae7c1bb4ec32914)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 29 Nov 2026 • 04:44 MYT — `aea01e9`

**docs(android): record command focus and OFF notification fixes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/aea01e99f188ac14b172322f9a4af4840465163b)

- ✏️ Updated: `android/release notes/0.3.6.md`

## 29 Nov 2026 • 04:37 MYT — `74146a1`

**build(android): simplify 0.3.6 APK filenames**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/74146a1e3a56ff18068492bb58afa771d5437c00)

- ✏️ Updated: `android/fastlane/Fastfile`

## 29 Nov 2026 • 04:37 MYT — `9a08c29`

**docs(android): note 0.3.6 APK asset rename**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9a08c2977e5d4a0253b4921651fc50d399805a96)

- ✏️ Updated: `android/release notes/0.3.6.md`

## 29 Nov 2026 • 04:06 MYT — `3b73bf6`

**release(android): publish Kirin Bots 0.3.6 APKs**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3b73bf600acd9f4639687008b207692b4f29fd82)

- ✏️ Updated: `android/release notes/0.3.6.md`

## 29 Nov 2026 • 03:38 MYT — `0f1a06a`

**fix(android music): extract bundled DAVE native library**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/0f1a06a1fb6df9b50e66a4f6a16edff87ed5f70c)

- ✏️ Updated: `android/app/build.gradle.kts`

## 29 Nov 2026 • 03:38 MYT — `9b9f0a5`

**fix(android music): pass app context to voice transport**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9b9f0a5e38f89d8d40a4e74e11f2a029003b037f)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicCommandPort.kt`

## 29 Nov 2026 • 03:38 MYT — `f3250b1`

**fix(android music): resolve bundled DAVE library through native path**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f3250b1b0a1e794573e1cbe2cfc26dc129094ca0)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/KoeVoiceTransport.kt`

## 29 Nov 2026 • 03:38 MYT — `690a076`

**chore(android): bump app version to 0.3.6**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/690a076859b17c015e1051bd80cb3aa7421095f4)

- ✏️ Updated: `android/buildsrc/version.kt`

## 29 Nov 2026 • 03:38 MYT — `ac623dd`

**docs(android): add 0.3.6 music native-loader fix notes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ac623dded7c1b4411a5d485a916dec5913ea2747)

- ➕ Added: `android/release notes/0.3.6.md`

## 29 Nov 2026 • 00:33 MYT — `75bc837`

**feat(android): port ping test embed card**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/75bc8378bda4ab5f360d123683d52159622b798b)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/DiscordBotRuntime.kt`

## 29 Nov 2026 • 00:33 MYT — `c09a90e`

**chore(android): bump app version to 0.3.5**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c09a90e9c2d2499faf89bc1ecf8822c1838fa549)

- ✏️ Updated: `android/buildsrc/version.kt`

## 29 Nov 2026 • 00:33 MYT — `e0563f9`

**docs(android): add 0.3.5 ping card release notes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/e0563f926b381c180820a23b18555092a8fe96a2)

- ➕ Added: `android/release notes/0.3.5.md`

## 29 Nov 2026 • 00:08 MYT — `2be54bb`

**fix(android music): use separate join notice embed card**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/2be54bb1e3423ffb724b6bb823175516555ec554)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicCommandPort.kt`

## 29 Nov 2026 • 00:07 MYT — `5107887`

**docs(android): correct 0.3.4 music join card notes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/5107887ce4fbc5da75e329c7a5eb20f182e19b99)

- ✏️ Updated: `android/release notes/0.3.4.md`

## 28 Nov 2026 • 23:56 MYT — `51ece42`

**docs(android): clarify join card response behavior**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/51ece423127b9734ff52e6eef0281f4d239f7b4b)

- ✏️ Updated: `android/release notes/0.3.4.md`

## 28 Nov 2026 • 23:56 MYT — `21e89d5`

**fix(android music): make join response the player card**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/21e89d57f3d7daa243e643ef624c9c4fae651ce8)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicCommandPort.kt`

## 28 Nov 2026 • 23:49 MYT — `9d48172`

**docs(android): record successful 0.3.4 verification**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9d48172627c943cb2b0df9938fccae1d6e5e2809)

- ✏️ Updated: `android/release notes/0.3.4.md`

## 28 Nov 2026 • 23:47 MYT — `3d8d66b`

**docs(android): note Windows music join-card parity**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3d8d66ba125a6e6d5914f55ea57ea66449daccb3)

- ✏️ Updated: `android/release notes/0.3.4.md`

## 28 Nov 2026 • 23:44 MYT — `f5d8512`

**chore(android): bump Kirin-Bots Android to 0.3.4**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f5d8512169251c563bd9f38db2c960be298b0b2d)

- ✏️ Updated: `android/buildsrc/version.kt`

## 28 Nov 2026 • 23:44 MYT — `677a30a`

**feat(android music): show player card after slash join**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/677a30a7a2a665db672152297fdd8882e890dd58)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicCommandPort.kt`

## 28 Nov 2026 • 23:44 MYT — `eb8b11a`

**docs(android): add Kirin-Bots 0.3.4 release notes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/eb8b11a3b1db5dd877c5932e7ea1cf67ebf433f4)

- ➕ Added: `android/release notes/0.3.4.md`

## 28 Nov 2026 • 23:29 MYT — `9dd0bd1`

**chore(android): bump Kirin-Bots Android to 0.3.3**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9dd0bd15f420d08f5ed203f5849977b58d75c4df)

- ✏️ Updated: `android/buildsrc/version.kt`

## 28 Nov 2026 • 23:29 MYT — `88c7b94`

**docs(android): add Kirin-Bots 0.3.3 release notes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/88c7b941cedf940ef07844c4d5a7f1733e2155d5)

- ➕ Added: `android/release notes/0.3.3.md`

## 28 Nov 2026 • 23:21 MYT — `451fc8e`

**fix(android): repair Card syntax after neumorphism revert**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/451fc8e588d82d7a51ab4b2724b5688f0740c7a6)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 23:16 MYT — `1d3b6af`

**revert(android ui): remove neumorphic surface modifiers**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/1d3b6aff7407644e6503037b87569e3c7573ff0e)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 23:16 MYT — `73a57de`

**revert(android ui): restore original Material theme**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/73a57decf1af1715aebc407f534fcba6fa3a45c1)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/theme/Theme.kt`

## 28 Nov 2026 • 22:21 MYT — `c8a308f`

**chore(android): bump Kirin-Bots Android to 0.3.2**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/c8a308fde2774e20bf0c49f5ebb0dbe86472bf46)

- ✏️ Updated: `android/buildsrc/version.kt`

## 28 Nov 2026 • 22:21 MYT — `1d40d19`

**docs(android): add Kirin-Bots 0.3.2 release notes**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/1d40d19ea56bc637975ea55ed0ccf28a687d931f)

- ➕ Added: `android/release notes/0.3.2.md`

## 28 Nov 2026 • 22:17 MYT — `e965bbf`

**test(android music): avoid Android JSON stub in local unit test**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/e965bbf04382c52489571c5ec9e715425577b10e)

- ✏️ Updated: `android/app/src/test/java/com/lanzkila/kirinbots/runtime/MusicLyricsClientTest.kt`

## 28 Nov 2026 • 22:13 MYT — `8560fb7`

**fix(android music): avoid invalid regex in lyric title matching**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8560fb7968a1f723eac1b2f0a3cc46f5608061af)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicLyricsClient.kt`

## 28 Nov 2026 • 22:09 MYT — `988d241`

**test(android music): cover Malay lyric matching and LiriQo ranking**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/988d2412201c23b17e07abeb6287ef1e4630bbe7)

- ✏️ Updated: `android/app/src/test/java/com/lanzkila/kirinbots/runtime/MusicLyricsClientTest.kt`

## 28 Nov 2026 • 22:09 MYT — `5e59788`

**fix(music): normalize lyric title version suffixes safely**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/5e59788af8e68d1eadb97a6bde69c7b330a958c9)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicLyricsClient.kt`

## 28 Nov 2026 • 22:08 MYT — `2e57b23`

**fix(android music): prevent cross-track lyric cache and fallback matches**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/2e57b23f6b85313f2cba1302380a765bcff9124d)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicLyricsClient.kt`

## 28 Nov 2026 • 22:08 MYT — `f78cb04`

**fix(android music): tighten lyric title and artist matching scores**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f78cb04889f58d676da801f257c8ddfea2974375)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicLyricsClient.kt`

## 28 Nov 2026 • 22:08 MYT — `be6be07`

**fix(android music): use selected LiriQo primary result first**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/be6be077488ec6386a52a1dca8c583f78f090b47)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicLyricsClient.kt`

## 28 Nov 2026 • 22:08 MYT — `d4c2f48`

**fix(android music): trust LiriQo matched result instead of fixed provider order**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/d4c2f4895910dc371aa05b8aa19ed8b4dd0b8ea4)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicLyricsClient.kt`

## 28 Nov 2026 • 22:08 MYT — `ab10f9b`

**fix(android music): add stricter title and artist matching**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ab10f9b8c1a4245d58c392f58981d6b20043634f)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/runtime/MusicLyricsClient.kt`

## 28 Nov 2026 • 22:01 MYT — `3f6d482`

**fix(ui): remove legacy surface from settings back button**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3f6d482ef1d47ffb48143d4c90785a7a9dc3aa39)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 21:59 MYT — `a6dd733`

**fix(ui): flatten additional settings surfaces without legacy outlines**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/a6dd733380577ec5d7056000544213df403de2dc)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/AdditionalSettingsPage.kt`

## 28 Nov 2026 • 21:59 MYT — `96aa29b`

**fix(ui): remove legacy neumorphic treatment from all settings pages**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/96aa29b19be92d6cc92e1a41220ab10f81df1736)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 21:56 MYT — `dfe8e93`

**fix(ui): improve Commands and FFmpeg dialog dark contrast**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/dfe8e93e3880b599ca7931c34fa4c39f470801e1)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 21:53 MYT — `80c48bc`

**fix(ui): remove legacy neumorphic outlines from console**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/80c48bc51f36941b2e8333c12915f5e47872c889)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 21:51 MYT — `3a46586`

**fix(ui): improve home power switch and mini console contrast**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3a465869db5baf679b39e8b973195328b2991b65)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 21:47 MYT — `8eacb2a`

**fix(ui): remove old outlines and improve engine version contrast**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8eacb2a90187f52db88c3e51221e98c0d8cc2ba3)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 21:47 MYT — `ed89ec6`

**fix(ui): replace leftover outlined settings controls**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ed89ec64f0946a6b2519b4d270ed888b8c68589a)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/AdditionalSettingsPage.kt`

## 28 Nov 2026 • 21:47 MYT — `3f11aed`

**fix(ui): remove legacy neumorphic outlines and lift dark surfaces**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3f11aed425742e4340342357d7a47b407e6eb0d4)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/theme/Theme.kt`

## 28 Nov 2026 • 20:43 MYT — `d4a170c`

**chore(android): prepare 0.3.1 persistent-signing update**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/d4a170c53e5ebbcea6b0b83bd0b9cd3c0df18543)

- ✏️ Updated: `android/buildsrc/version.kt`
- ➕ Added: `android/release notes/0.3.1.md`

## 28 Nov 2026 • 20:41 MYT — `ed49ead`

**chore(android): remove one-time keystore setup scripts**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ed49ead90cf6e49227263b464f0348d292648383)

- ✏️ Updated: `android/release notes/0.3.0.md`
- ➖ Deleted: `android/tools/README.md`
- ➖ Deleted: `android/tools/copy-signing-keystore-secret.cmd`
- ➖ Deleted: `android/tools/copy-signing-keystore-secret.ps1`
- ➖ Deleted: `android/tools/generate-signing-keystore.cmd`
- ➖ Deleted: `android/tools/generate-signing-keystore.ps1`

## 28 Nov 2026 • 20:23 MYT — `f37c885`

**fix(android): save signing key Base64 locally**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/f37c8857d7f7fbf67e32846d9fde6128083987ea)

- ✏️ Updated: `android/release notes/0.3.0.md`
- ✏️ Updated: `android/tools/README.md`
- ✏️ Updated: `android/tools/copy-signing-keystore-secret.ps1`

## 28 Nov 2026 • 20:13 MYT — `4e355a9`

**fix(android): harden Windows keystore setup scripts**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/4e355a92fa6c16088fc32ce339c38c398b5f94df)

- ✏️ Updated: `android/.gitignore`
- ✏️ Updated: `android/release notes/0.3.0.md`
- ➕ Added: `android/tools/README.md`
- ➕ Added: `android/tools/copy-signing-keystore-secret.cmd`
- ✏️ Updated: `android/tools/copy-signing-keystore-secret.ps1`
- ➕ Added: `android/tools/generate-signing-keystore.cmd`
- ✏️ Updated: `android/tools/generate-signing-keystore.ps1`

## 28 Nov 2026 • 20:02 MYT — `02f3d34`

**fix(android): make keystore generation fully preset**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/02f3d34c8caaa575d1768ccc0e48b1ddd68a8ee0)

- ✏️ Updated: `android/tools/generate-signing-keystore.ps1`

## 28 Nov 2026 • 20:02 MYT — `ba7f9f2`

**build(android): add persistent APK signing setup**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/ba7f9f21f2aebd6e31a5eb594f80564d2fa4431a)

- ✏️ Updated: `android/app/build.gradle.kts`
- ✏️ Updated: `android/release notes/0.3.0.md`
- ➕ Added: `android/signing/.gitignore`
- ➕ Added: `android/signing/README.md`
- ➕ Added: `android/tools/copy-signing-keystore-secret.ps1`
- ➕ Added: `android/tools/generate-signing-keystore.ps1`

## 28 Nov 2026 • 19:56 MYT — `54656bf`

**style(android): stagger command card reveal animations**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/54656bf3bdae023eacce11b1de77765778bf6367)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`
- ✏️ Updated: `android/release notes/0.3.0.md`

## 28 Nov 2026 • 19:48 MYT — `7f3cb91`

**fix(android): focus newly opened command categories**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/7f3cb91e2015354453de5f12415904ab3f8ac81b)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`
- ✏️ Updated: `android/release notes/0.3.0.md`

## 28 Nov 2026 • 19:40 MYT — `4e7e738`

**style(android): apply neumorphism light and dark app-wide**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/4e7e738631d521ffacd2349985d403be4718e5f4)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/AdditionalSettingsPage.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/theme/Theme.kt`
- ✏️ Updated: `android/release notes/0.3.0.md`

## 28 Nov 2026 • 19:19 MYT — `422a1c0`

**feat(android): add experimental neumorphism theme**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/422a1c07eb2a118919a440a453ce24448a1f4690)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/AdditionalSettingsPage.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/theme/Theme.kt`
- ✏️ Updated: `android/release notes/0.3.0.md`

## 28 Nov 2026 • 19:10 MYT — `8652a7e`

**feat(android): move settings out of hamburger menu**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/8652a7e986cfd87525b3cdf216db4c3b206b45f7)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`
- ✏️ Updated: `android/release notes/0.3.0.md`

## 28 Nov 2026 • 19:03 MYT — `7f28e44`

**chore(android): prepare 0.3.0 release notes and version**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/7f28e44d62885585e42e8d8a3c27f3540aabcd44)

- ✏️ Updated: `android/buildsrc/version.kt`
- ➕ Added: `android/release notes/0.3.0.md`

## 28 Nov 2026 • 18:56 MYT — `3ace4d8`

**feat(android): expand and group app settings**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/3ace4d88f7c24adb40404258f48c070fb0ab8ab9)

- ➕ Added: `android/app/src/main/java/com/lanzkila/kirinbots/ui/AdditionalSettingsPage.kt`
- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 18:35 MYT — `9ff9444`

**fix(android): avoid Build icon name collision**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9ff944490d5413eab6a3a2f5becd8134c1c21789)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 18:34 MYT — `9fbbded`

**fix(android): read yt-dlp version through Python bridge**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/9fbbdedf5c168069ad4c478797f060d33dc48ef4)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/media/YtDlpEngine.kt`

## 28 Nov 2026 • 18:34 MYT — `73dfc38`

**feat(android): expose yt-dlp version from Python bridge**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/73dfc381a65de4d8d16f8610b8d6f1fe9481bd55)

- ✏️ Updated: `android/app/src/main/python/ytdlp_bridge.py`

## 28 Nov 2026 • 18:33 MYT — `7839f48`

**fix(android): correct engine manager accordion and version checks**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/7839f4820a8faf990fac7ea60f7182472d9ab079)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 18:32 MYT — `47f7033`

**feat(android): add compact media engine manager**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/47f7033befaf15f8ab2c1c339fe16f5facc0a90c)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 18:31 MYT — `279c02c`

**feat(android): expose bundled yt-dlp version**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/279c02c6e104af437427f0ba7436bde188a3fc4f)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/media/YtDlpEngine.kt`

## 28 Nov 2026 • 18:22 MYT — `352b25d`

**feat(android): make command categories single-open dropdowns**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/352b25dcaf822e384e535a14ca1a288479e9c9b2)

- ✏️ Updated: `android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt`

## 28 Nov 2026 • 14:54 MYT — `84a8a48`

**docs(android): document 0.2.0 release candidate**  
By **Lanz Magick** • [View commit](https://github.com/Lanzkila/Kirin-Bots/commit/84a8a483a06a250ba9b3576ca5b896e1edd7f05f)

- ✏️ Updated: `android/README.md`

---

_This file is refreshed when android/ changes are pushed or when this workflow is run manually. Commits older than one month roll out of the generated history._
