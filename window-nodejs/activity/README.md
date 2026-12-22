# Kirin Video Player Activity

Activity web app untuk playback video YouTube dalam paparan Discord yang lebih besar. Ia menggunakan YouTube IFrame Player rasmi; ia tidak memuat turun atau memintas media YouTube.

## Cara kerja
1. /yt link membaca metadata ringkas melalui yt-dlp dan menghantar panel Kirin Video Player.
2. Tekan BUKA KIRIN VIDEO PLAYER pada panel.
3. Discord melancarkan Activity dan menghantar custom_id video kepada Activity.
4. Activity memuatkan YouTube IFrame Player dalam bekas responsif 16:9. Kawalan playback, volume, fullscreen dan pilihan kualiti disediakan oleh player YouTube.

Live stream kekal menggunakan laluan panel Live sedia ada. /video dan Music Player tidak diubah.

## Persediaan sekali sahaja

### Application ID
Buka config.js dan gantikan REPLACE_WITH_DISCORD_APPLICATION_ID dengan CLIENT_ID daripada .env bot. Application ID ialah ID awam; jangan masukkan Bot Token atau Client Secret.

### GitHub Pages
1. Buka Settings → Pages dalam repo.
2. Tetapkan Build and deployment → Source kepada GitHub Actions.
3. Workflow Kirin Video Player Activity Pages menerbitkan folder window-nodejs/activity.
4. URL Activity: https://lanzkila.github.io/Kirin-Bots/

### Discord Developer Portal
Dalam aplikasi Discord yang sama dengan bot:
- Buka Activities → Settings dan enable Activities.
- Di Activities → URL Mappings, tambah prefix / dengan target lanzkila.github.io/Kirin-Bots.
- Tambah prefix /discord-sdk dengan target cdn.jsdelivr.net untuk Embedded App SDK.
- Tambah prefix /youtube dengan target www.youtube.com supaya IFrame Player API boleh dicapai melalui Discord proxy.
- Aktifkan platform Desktop, Web dan/atau Mobile yang hendak diuji.

Selepas Pages deploy berjaya dan URL Mapping disimpan, restart bot dan jalankan /yt link dengan URL satu video YouTube.

## Pratonton layout di browser
Buka https://lanzkila.github.io/Kirin-Bots/?video=abcdefghijk untuk melihat layout. Mod browser hanya pratonton; pelancaran Activity sebenar mesti berlaku dalam Discord.

## Had dan keselamatan
- Playback tertakluk pada tetapan embedding dan sekatan video oleh pemilik YouTube.
- Video private, age-restricted atau embedding-disabled mungkin tidak boleh dimainkan. Activity tidak cuba memintas sekatan tersebut.
- Autoplay boleh disekat oleh polisi browser; tekan Play dalam player jika perlu.
- URL CDN sementara dan had attachment Discord tidak digunakan untuk laluan Video Player Activity.
- CI mengesahkan sintaks dan ujian unit; playback sebenar perlu diuji dalam Discord selepas persediaan Developer Portal.