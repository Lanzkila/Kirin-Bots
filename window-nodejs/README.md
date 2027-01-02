# Kirin Discord Bot v2

Bot Discord berasaskan Node.js dengan welcome, leave, auto-role, log dan moderation. Windows desktop shell berasaskan Tauri turut tersedia di [../desktop/](../desktop/README.md) dan menggunakan bot yang sama.

<p align="center">
  <img src="https://img.shields.io/badge/Node.js-min%2022.12.0-339933?logo=nodedotjs&logoColor=white" alt="Minimum supported Node.js 22.12.0">
  <img src="https://img.shields.io/badge/CI%20runtime-24.17.0-339933?logo=nodedotjs&logoColor=white" alt="Node.js 24.17.0 used by CI">
</p>

<details>
<summary>Fungsi</summary>

- Welcome dan leave dalam embed
- Auto-role untuk ahli baru
- Channel log tindakan moderation
- `/warn`, `/warnings`, `/clearwarnings`
- `/timeout`, `/kick`, `/ban`, `/unban`
- `/purge`, `/lock`, `/unlock`, `/slowmode`
- `/userinfo`, `/serverinfo`, `/ping`, `/help`
- Tetapan setiap server disimpan automatik
- XP chat dan voice, `/rank`, `/leaderboard`
- Temp voice channel melalui `/settempvoice`
- Gemini AI: `/ai`, mention bot dan `/setaichannel`
- YouTube video preview: `/yt` dan `~yt` menerima pautan Share YouTube biasa atau YouTube Music (`music.youtube.com/watch?v=...`), menormalkan ID kepada URL video `youtube.com/watch?v=...`, lalu memaparkan thumbnail/player video native Discord — bukan audio. Panel metadata Kirin kekal berasingan; panel status Live dinyahaktifkan. `/video` kekal berasingan.
- Muzik dengan panel kawalan gaya Lara: `/play`, `/nowplaying`, `/pause`, `/resume`, `/skip`, `/back`, `/stop`, `/queue`, `/loop`, `/shuffle`, `/autoplay`, `/volume`
- Player skin RGB dengan 14 warna berputar; warna aksen yang sama digunakan pada panel player dan paparan/receipt queue. HEX tersuai turut digunakan pada kedua-duanya (request batal kekal merah).
- Lyrics panel untuk lagu semasa melalui butang **Lirik lagu** pada panel player, slash command `/lyrics` atau prefix `~lyrics`. LiriQo menggabungkan Apple Music, YouTube Music, PetitLyrics, NetEase, Unison, QQ Music, Kuwo, Migu dan KuGou; LRCLIB kekal sebagai fallback bebas. PetitLyrics diberi keutamaan untuk metadata Jepun, manakala sumber lain dicuba untuk lagu Melayu, Indonesia dan English. Panel menunjukkan provider, menyokong LRC bertimestamp serta pagination. Ketersediaan bergantung pada katalog setiap lagu.
- AniList lengkap: notifikasi airing, seasonal, jadual season, studio, manga, staff/seiyuu dan trending
- Semua sumber notifikasi menggunakan satu laluan `/notify add`: pilih `Source` dalam dropdown sedia ada, kemudian isi `URL`. Pilihan termasuk YouTube, Twitch, GitHub, TikTok, Instagram, Bluesky, Mastodon, Medium, Tumblr, Substack dan RSS/Atom. Setiap platform mempunyai modul tersendiri di `src/feeds/<platform>/`; `src/feeds/index.js` menyelaraskan pendaftaran, polling, checkpoint dan penghantaran. Data langganan disimpan dalam `data/advanced.json` pada `guilds[].feeds[]`.
- TikTok hanya menerima profil awam. Video dan LIVE menggunakan feed RSSHub berasingan (`/tiktok/user/@username` dan `/tiktok/live/@username`) tanpa TikTok ENV tambahan. Kad video memaparkan cover, avatar, nama/handle, caption, bio dan tarikh; kad LIVE memaparkan status, tajuk, bio dan butang masuk ke LIVE/profil. Checkpoint video dan LIVE disimpan berasingan. RSSHub boleh terjejas oleh sekatan anti-bot TikTok.
- Instagram menggunakan laluan RSSHub awam berasaskan scraper (Picnob/Picuki). Ia pilihan best-effort: feed boleh gagal akibat perubahan sekatan Instagram atau gangguan penyedia RSSHub. Tiada login Instagram, akses akaun private atau pintasan anti-bot. Facebook dan X tidak disediakan kerana tiada laluan feed awam yang boleh diharap dalam integrasi ini.
- Bluesky menggunakan RSS profil awam; Mastodon bergantung pada keterlihatan akaun dan RSS instance; Medium, Tumblr dan Substack menggunakan endpoint feed awam masing-masing. Feed RSS/Atom umum kekal tersedia untuk sumber lain.
- Discord Presence global melalui `/presence set`, `auto`, `status` dan `reset`; Manual/Auto, Playing/Listening/Watching/Competing serta override sebenar daripada Music/Voice. Hanya pemilik bot atau pemilik aplikasi/team boleh mengubah tetapan.

</details>

<details>
<summary>1. Persediaan Discord Developer Portal</summary>

1. Buka aplikasi bot kau dan pergi ke **Bot**.
2. Hidupkan **Server Members Intent** dan **Message Content Intent**.
3. Jangan kongsi token dengan sesiapa. Kalau pernah terkongsi, tekan **Reset Token**.
4. Pergi ke **OAuth2 > URL Generator**.
5. Pilih scope `bot` dan `applications.commands`.
6. Pilih permission: View Channels, Send Messages, Embed Links, Read Message History, Manage Roles, Moderate Members, Kick Members, Ban Members, Manage Messages dan Manage Channels.
7. Buka URL yang dijana lalu masukkan bot ke server.

</details>

<details>
<summary>2. Jalankan bot</summary>

Pasang Node.js 22.12 atau lebih baru (selaras dengan `engines` dalam `package.json`), kemudian buka terminal dalam folder projek:

```bash
npm install
```

Salin `.env.example` menjadi `.env`, kemudian isi:

```env
DISCORD_TOKEN=token_bot_kau
CLIENT_ID=application_id_kau
GUILD_ID=id_server_ujian_kau
GEMINI_API_KEY=api_key_gemini_kau
FFMPEG_PATH=ffmpeg
YTDLP_PATH=yt-dlp
TWITCH_CLIENT_ID=
TWITCH_CLIENT_SECRET=
```

Selepas `.env` siap, daftarkan slash commands kemudian hidupkan bot:

```bash
npm run deploy
npm start
```

`npm run deploy` menghantar/menyegerakkan slash commands ke Discord. Jalankan semasa persediaan pertama atau selepas menambah/mengubah slash command. Untuk restart biasa apabila command tidak berubah, cukup jalankan `npm start`.

Selepas bot online, jalankan `/setup` di Discord. Pilih channel welcome, leave, log dan auto-role. Pilihan yang tidak diisi tidak akan mengubah tetapan lama.

</details>

<details>
<summary>FFmpeg dan yt-dlp dalam folder MPC-HC</summary>

Bot tidak mengubah fail MPC-HC. Isi lokasi penuh kedua fail dalam `.env`, contohnya:

```env
FFMPEG_PATH=C:\Program Files\MPC-HC\ffmpeg.exe
YTDLP_PATH=C:\Program Files\MPC-HC\yt-dlp.exe
```

Gunakan lokasi sebenar pada laptop. Tanda petik biasanya tidak diperlukan dalam `.env`. Jika nama folder atau fail berbeza, sesuaikan nilainya.

</details>

<details>
<summary>Tetapan fitur baru</summary>

```text
/setaichannel       Channel yang semua mesejnya dibalas AI
/settempvoice       Voice channel pencipta bilik sementara
/notify add         Pilih platform (Source), kemudian masukkan URL profil/channel/feed
/notify list        Lihat semua sumber dan channel notifikasi
/notify remove      Buang sumber mengikut ID
/animeairing        Jadual AniList akan datang
/anilist seasonal   Senarai anime season
/anilist schedule   Jadual anime mengikut season/hari
/anilist studio     Cari studio AniList
/anilist manga      Cari manga AniList
/anilist staff      Cari staff/seiyuu AniList
/anilist trending   Anime/manga trending AniList
/reminder           Reminder selepas beberapa minit
/presence set       Tetapkan activity manual bot secara global
/presence auto      Hidupkan/matikan Auto rotation dan interval 30–3600 saat
/presence status    Lihat activity efektif dan mod semasa
/presence reset     Kembali kepada Playing /help dan matikan Auto
```

YouTube notification memerlukan **Channel ID** seperti `UC...`, bukan nama channel. GitHub memakai format `owner/repository`. Untuk TikTok dan Instagram, masukkan URL profil awam (contoh `https://www.tiktok.com/@nama` atau `https://www.instagram.com/nama/`). TikTok menggunakan RSSHub awam; Instagram bergantung pada scraper awam RSSHub dan tidak dijamin sentiasa tersedia. Bluesky, Mastodon, Medium, Tumblr dan Substack akan ditukar kepada URL feed awam platform masing-masing. Gunakan `/notify list` untuk melihat destinasi setiap feed dan `/notify remove` untuk membuangnya. Sumber MAL dan Telegram masih dikendalikan melalui modul notifikasi masing-masing; bot tidak memintas akaun private.

</details>

<details>
<summary>Music Player Colors</summary>

Gunakan command prefix server untuk menukar skin player:

```text
<prefix>skin rgb
<prefix>skin #7C5CFF
```

Mod RGB berputar melalui 14 warna setiap kali keadaan panel berubah. Music Queue dan kad lagu yang baru dimasukkan menggunakan aksen aktif yang sama. HEX tersuai turut dikongsi oleh player dan queue; kad request yang dibatalkan kekal merah.

</details>

<details>
<summary>Penting tentang role</summary>

Letakkan role bot **di atas** role ahli/moderator yang mahu diurus. Auto-role juga mesti berada di bawah role bot. Kalau tidak, Discord akan menolak tindakan tersebut.

Untuk hosting 24/7, folder ini boleh dijalankan pada VPS atau platform Node.js. Jangan upload fail `.env` ke GitHub.

</details>

<details>
<summary>L4D2 Manual Publisher</summary>

Use the /l4d2 map or /l4d2 addon command to publish your own L4D2 map and add-on posts in Discord using Kirin's custom embed cards. Posts are created manually from the information, preview image and link you submit. No automatic Steam scan or local game log monitoring is used. See [L4D2.md](L4D2.md) for the command guide.

</details>

<details>
<summary>KirinBackup Universal (.kbu)</summary>

Windows CMD/NodeJS, Android and Windows Desktop use the `KirinBots.KirinBackup v1` archive contract. Desktop calls this same Windows NodeJS adapter through its existing bundled runtime; it does not start a second bot or backup engine.

The Windows adapter writes ten reviewed logical stores:

- **Shared core:** `bot`, `community`, `leveling`, `music`, and `anime_watchlist`.
- **Windows optional extensions:** `server_integrations` (RSS/AniList/MAL and level-reward configuration), `social_subscriptions` (YouTube/Twitch/GitHub), `telegram_bridges` (bridge configuration only), `notification_preferences` (Quiet Hours only), and `presence_preferences` (Manual/Auto settings).

The five Windows extension stores are optional archive entries. Current Android readers may skip them until their native adapters support those IDs; this does not prevent restoring the five shared core stores. A `.kbu` full backup means all stores registered by its writer, not every file in the application's data directory.

### Create a backup

Run from the `window-nodejs/` folder with the bot stopped:

```powershell
npm run backup:create -- "D:\Backups\KirinBots.kbu"
```

The destination must be an absolute path outside the bot's `data/` folder. The owner-only Discord `/backup` command creates and attaches the same universal `.kbu` archive while the bot is running using its synchronous snapshot path.

### Inspect before restore

```powershell
npm run backup:inspect -- "D:\Backups\KirinBots.kbu"
```

Inspect validates the manifest, archive paths, supported store schemas and SHA-256 checksums without changing current data.

### Restore

1. Stop the bot and close any other Kirin Bots process using the same data folder.
2. Run:

```powershell
npm run backup:restore -- "D:\Backups\KirinBots.kbu" --yes
```

Restore refuses to run while the runtime lock is active. It snapshots every file that will change, validates and stages the restore, then applies atomic writes. If a write fails, already-applied files are rolled back. Keep the safety snapshot until the bot has restarted and its data has been checked.

The adapter preserves target-local Telegram cursors/queues, notification history/attachments, social and feed polling checkpoints, active Music/Voice sessions, retry state and Presence runtime. Credentials, `.env`, API keys, logs, caches and downloaded media are never exported.

### Convert a legacy Windows ZIP

Older `kirin-discord-bot-full-data-backup` v1 ZIP files can be converted to `.kbu` without changing the original archive:

```powershell
npm run backup:import -- "D:\Backups\old-kirin-backup.zip" "D:\Backups\KirinBots-imported.kbu"
npm run backup:inspect -- "D:\Backups\KirinBots-imported.kbu"
```

The converter requires the bot to be stopped, accepts only the known Windows ZIP manifest, imports only explicitly allowlisted JSON stores and ignores attachments, logs, temporary files and other payloads. It never overwrites an existing destination. Review the converted `.kbu` with `inspect` before running a separate `restore` command.

Legacy ZIP is now a read-only migration input. Legacy Android ZIP import and server-scoped archive import remain separate work. `notification-feed.json` is local event history and is intentionally excluded from portable backup.

</details>

<details>
<summary>Changelog</summary>

See [Windows Changelog](CHANGELOG.md) for the automatically generated history of changes from the last month.

</details>
