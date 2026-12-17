# Kirin Discord Bot v2

Bot Discord berasaskan Node.js dengan welcome, leave, auto-role, log dan moderation. Windows desktop shell berasaskan Tauri turut tersedia di [../desktop/](../desktop/README.md) dan menggunakan bot yang sama.

## Fungsi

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
- Muzik dengan panel kawalan gaya Lara: `/play`, `/nowplaying`, `/pause`, `/resume`, `/skip`, `/back`, `/stop`, `/queue`, `/loop`, `/shuffle`, `/autoplay`, `/volume`
- Player skin RGB dengan 14 warna berputar; warna aksen yang sama digunakan pada panel player dan paparan/receipt queue. HEX tersuai turut digunakan pada kedua-duanya (request batal kekal merah).
- Lyrics panel untuk lagu semasa melalui butang **Lirik lagu** pada panel player, slash command `/lyrics` atau prefix `~lyrics`. LiriQo menggabungkan Apple Music, YouTube Music, PetitLyrics, NetEase, Unison, QQ Music, Kuwo, Migu dan KuGou; LRCLIB kekal sebagai fallback bebas. PetitLyrics diberi keutamaan untuk metadata Jepun, manakala sumber lain dicuba untuk lagu Melayu, Indonesia dan English. Panel menunjukkan provider, menyokong LRC bertimestamp serta pagination. Ketersediaan bergantung pada katalog setiap lagu.
- AniList lengkap: notifikasi airing, seasonal, jadual season, studio, manga, staff/seiyuu dan trending
- Notifikasi YouTube, Twitch live, GitHub releases dan RSS (termasuk feed MAL/Telegram/TikTok yang tersedia)

## 1. Persediaan Discord Developer Portal

1. Buka aplikasi bot kau dan pergi ke **Bot**.
2. Hidupkan **Server Members Intent** dan **Message Content Intent**.
3. Jangan kongsi token dengan sesiapa. Kalau pernah terkongsi, tekan **Reset Token**.
4. Pergi ke **OAuth2 > URL Generator**.
5. Pilih scope `bot` dan `applications.commands`.
6. Pilih permission: View Channels, Send Messages, Embed Links, Read Message History, Manage Roles, Moderate Members, Kick Members, Ban Members, Manage Messages dan Manage Channels.
7. Buka URL yang dijana lalu masukkan bot ke server.

## 2. Jalankan bot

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

## FFmpeg dan yt-dlp dalam folder MPC-HC

Bot tidak mengubah fail MPC-HC. Isi lokasi penuh kedua fail dalam `.env`, contohnya:

```env
FFMPEG_PATH=C:\Program Files\MPC-HC\ffmpeg.exe
YTDLP_PATH=C:\Program Files\MPC-HC\yt-dlp.exe
```

Gunakan lokasi sebenar pada laptop. Tanda petik biasanya tidak diperlukan dalam `.env`. Jika nama folder atau fail berbeza, sesuaikan nilainya.

## Tetapan fitur baru

```text
/setaichannel       Channel yang semua mesejnya dibalas AI
/settempvoice       Voice channel pencipta bilik sementara
/notify add         YouTube Channel ID, GitHub owner/repo atau URL RSS
/animeairing        Jadual AniList akan datang
/anilist seasonal   Senarai anime season
/anilist schedule   Jadual anime mengikut season/hari
/anilist studio     Cari studio AniList
/anilist manga      Cari manga AniList
/anilist staff      Cari staff/seiyuu AniList
/anilist trending   Anime/manga trending AniList
/reminder           Reminder selepas beberapa minit
```

YouTube notification memerlukan **Channel ID** seperti `UC...`, bukan nama channel. GitHub memakai format `owner/repository`. Sumber MAL, Telegram atau TikTok perlu URL RSS/feed yang boleh diakses; bot tidak memintas akaun private.

## Music Player Colors

Gunakan command prefix server untuk menukar skin player:

```text
<prefix>skin rgb
<prefix>skin #7C5CFF
```

Mod RGB berputar melalui 14 warna setiap kali keadaan panel berubah. Music Queue dan kad lagu yang baru dimasukkan menggunakan aksen aktif yang sama. HEX tersuai turut dikongsi oleh player dan queue; kad request yang dibatalkan kekal merah.

## Penting tentang role

Letakkan role bot **di atas** role ahli/moderator yang mahu diurus. Auto-role juga mesti berada di bawah role bot. Kalau tidak, Discord akan menolak tindakan tersebut.

Untuk hosting 24/7, folder ini boleh dijalankan pada VPS atau platform Node.js. Jangan upload fail `.env` ke GitHub.



## L4D2 Manual Publisher

Use the /l4d2 map or /l4d2 addon command to publish your own L4D2 map and add-on posts in Discord using Kirin's custom embed cards. Posts are created manually from the information, preview image and link you submit. No automatic Steam scan or local game log monitoring is used. See [L4D2.md](L4D2.md) for the command guide.

## KirinBackup Universal (.kbu)

Windows CMD/NodeJS, Android and Windows Desktop use one portable `KirinBots.KirinBackup v1` archive. Desktop invokes the same Windows NodeJS engine; it does not create another bot process or backup implementation.

### Create a backup

Run from the `windows/` folder while the bot is running or stopped:

```powershell
npm run backup:create -- "D:\\Backups\\KirinBots.kbu"
```

The destination must be an absolute path outside the bot's `data/` folder. The bot's `/backup` Discord command also sends the same universal `.kbu` archive.

### Inspect before restore

```powershell
npm run backup:inspect -- "D:\\Backups\\KirinBots.kbu"
```

Inspect validates the manifest, ZIP paths, supported store schemas and SHA-256 checksums without changing the current data.

### Restore

1. Stop the bot and close any other Kirin Bots process using the same data folder.
2. Run:

```powershell
npm run backup:restore -- "D:\\Backups\\KirinBots.kbu" -- --yes
```

Restore refuses to run while the runtime lock is active. It snapshots every native file that will be changed before applying atomic writes. If any write fails, the adapter rolls back the files already applied. Keep the snapshot until the bot has been started and verified.

The v1 adapter currently transfers five reviewed stores: bot settings/warnings, community data, leveling data, music preferences/history/playlists/favorites, and anime watchlists. Tokens, API credentials, cache, logs, temporary data and active Music/Voice sessions are excluded. Server-scoped archives and legacy ZIP import remain separate migration work.

## Changelog

See [Windows Changelog](CHANGELOG.md) for the automatically generated history of changes from the last month.
