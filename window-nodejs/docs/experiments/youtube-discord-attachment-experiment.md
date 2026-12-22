# YouTube Discord Attachment Experiment

Eksperimen ini berada di luar src/video.js dan tidak diimport oleh runtime bot utama. Ia menyambung eksperimen playback awal: calon MP4 hanya diteruskan selepas semakan embedding lulus.

## Tujuan

Menguji laluan penghantaran video yang Discord boleh paparkan sebagai pemain inline:

1. Semak URL YouTube melalui modul eksperimen playback sedia ada.
2. Berhenti jika embedding/akses ditolak atau tidak dapat disahkan.
3. Pilih MP4 progresif gabungan audio + video yang telah dikenal pasti oleh eksperimen asal.
4. Muat turun hanya dari HTTPS *.googlevideo.com dengan redirect terhad.
5. Semak MIME, signature MP4 dan saiz sebenar.
6. Hantar fail sebagai attachment melalui Discord API, bukan menghantar URL CDN sebagai mesej biasa.

Eksperimen ini hanya untuk video milik sendiri atau kandungan yang pemiliknya memberi kebenaran untuk dimuat naik semula. Flag --confirm-rights wajib digunakan; ia tidak memintas hak cipta atau tetapan embedding pemilik. Jika oEmbed/extractor melaporkan embedding disekat, tiada muat turun atau penghantaran akan dibuat.

## Keperluan

- Node.js 22.12 atau lebih baharu.
- Kebergantungan projek dipasang (npm install).
- yt-dlp tersedia melalui PATH atau YTDLP_PATH dalam fail .env.
- DISCORD_TOKEN dalam .env.
- Bot berada dalam server sasaran, dengan permission View Channel, Send Messages dan Attach Files.
- Channel ID Discord untuk channel ujian.

## Jalankan

Dari folder window-nodejs/:

### 1. Uji fail MP4 yang sudah ada

Gunakan fail discord-video-test.mp4 yang dimuat turun dan kau sudah sahkan boleh dimainkan dalam Discord. Mod ini membaca fail tempatan yang kau pilih lalu menghantarnya sebagai attachment; ia **tidak** menjalankan yt-dlp atau mengambil semula video dari YouTube. Mod --file juga tidak memerlukan fail youtube-playback-experiment.js berada di sebelahnya.

    node src/experiments/youtube-discord-attachment-experiment.js --file "C:\\Users\\USER\\Downloads\\discord-video-test.mp4" CHANNEL_ID --confirm-rights

Gantikan path dengan lokasi sebenar fail di komputer kau. Pastikan .env mempunyai DISCORD_TOKEN dan bot mempunyai permission Attach Files pada channel ujian. Output ATTACHMENT_SENT bermaksud Discord menerima attachment; semak player inline dalam chat.

### 2. Uji aliran YouTube yang dibenarkan


    node src/experiments/youtube-discord-attachment-experiment.js --confirm-rights "https://www.youtube.com/watch?v=VIDEO_ID" CHANNEL_ID

Contoh format sahaja (jangan gunakan kandungan pihak ketiga tanpa kebenaran):

    node src/experiments/youtube-discord-attachment-experiment.js --confirm-rights "https://youtu.be/VIDEO_ID" 123456789012345678

Channel ID ialah ID numerik Discord, bukan nama channel atau mention #channel.

## Had saiz dan kawalan rangkaian

- Default muat naik: 20 MiB.
- Pilihan konfigurasi: KIRIN_EXPERIMENT_MAX_UPLOAD_BYTES, julat 1 MiB hingga 24 MiB. Had ini mengekalkan request di bawah had Create Message 25 MiB.
- Kandungan dihadkan ketika streaming; Content-Length diperiksa lebih awal jika tersedia.
- Data disimpan dalam memori setakat had tersebut sahaja; tiada fail sementara ditinggalkan di disk.
- URL media mesti HTTPS dan host googlevideo.com; redirect maksimum tiga hop dan setiap destinasi disahkan semula.
- Timeout muat turun 45 saat dan penghantaran Discord 30 saat.
- URL CDN sementara tidak dicetak ke terminal atau disimpan dalam log.
- Jika CDN pulangkan 403/URL tamat tempoh, jalankan semakan baharu untuk mendapatkan URL sementara yang segar. Tiada cookies, login, proxy atau client alternatif digunakan.

## Status utama

- ATTACHMENT_SENT: Discord menerima MP4 sebagai attachment. Masih perlu periksa paparan player inline pada klien sebenar.
- EMBEDDING_RESTRICTED / status precheck lain: proses berhenti sebelum muat turun.
- FILE_TOO_LARGE: saiz media melebihi had eksperimen; tiada mesej dihantar.
- INVALID_MP4 / INVALID_MEDIA_TYPE: respons bukan fail MP4 yang sah.
- MEDIA_DOWNLOAD_FAILED: CDN gagal/tamat tempoh atau sambungan terputus.
- DISCORD_SEND_FAILED: Discord menolak attachment; semak saiz maksimum dan permission Attach Files.

## Pengasingan dan penerimaan

- Tidak mengubah src/video.js, src/index.js, command video, Music/Voice runtime, package.json atau lockfile.
- Tidak membuka sesi Gateway kedua; penghantaran menggunakan HTTP Discord API dengan token bot sedia ada.
- Tiada integrasi automatik dalam bot utama.
- Ujian automatik menggunakan fetch/inspection mock; ia tidak membuktikan upload sebenar ke server.
- Jangan tandakan eksperimen selesai sehingga ujian live ke channel ujian berjaya dan player inline disahkan pada Discord desktop serta Android.
