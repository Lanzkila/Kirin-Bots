# Kirin Discord Bot v2

Bot Discord berasaskan Node.js dengan welcome, leave, auto-role, log dan moderation.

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

Pasang Node.js 20 atau lebih baru, kemudian buka terminal dalam folder projek:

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

Daftarkan slash commands dan hidupkan bot:

```bash
npm run deploy
npm start
```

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

## Penting tentang role

Letakkan role bot **di atas** role ahli/moderator yang mahu diurus. Auto-role juga mesti berada di bawah role bot. Kalau tidak, Discord akan menolak tindakan tersebut.

Untuk hosting 24/7, folder ini boleh dijalankan pada VPS atau platform Node.js. Jangan upload fail `.env` ke GitHub.


## L4D2 Dashboard

The Windows bot includes a local Left 4 Dead 2 map activity dashboard and Steam Workshop feed. It can monitor map-loading output from the local console.log, record maps manually, and track Workshop items. See [L4D2.md](L4D2.md) for setup. Local map detection requires the Node.js bot to run on the same PC as the game. SourceMod integration is deferred to a later phase.
