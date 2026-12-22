# YouTube Playback Experiment

Eksperimen ini diasingkan daripada \`src/video.js\`. Ia bukan sebahagian daripada command atau runtime bot utama dan tidak mengubah kad video yang sedang digunakan.

## Tujuan

Menguji sama ada video YouTube yang memang membenarkan embedding mempunyai URL MP4 progresif yang boleh dicuba melalui pemain media Discord.

Eksperimen ini **tidak memintas** tetapan embedding pemilik video. Jika YouTube menolak semakan embedding, proses berhenti sebelum yt-dlp diminta membaca format media.

## Keperluan

- Node.js 22.12 atau lebih baharu.
- \`yt-dlp\` tersedia melalui PATH, atau executable ditetapkan melalui \`YTDLP_PATH\`.
- Sambungan internet.

## Jalankan

Dari folder \`window-nodejs/\`:

\`\`\`powershell
node src/experiments/youtube-playback-experiment.js "https://www.youtube.com/watch?v=VIDEO_ID"
\`\`\`

Masukkan URL video tunggal: \`watch\`, \`youtu.be\`, \`live\`, \`shorts\` atau \`embed\`. Pautan channel dan playlist tidak diterima.

## Aliran eksperimen

1. Normalisasi pautan kepada ID video dan URL watch kanonik.
2. Semak YouTube oEmbed:
   - HTTP 200 dengan metadata sah: teruskan ke pemeriksaan format.
   - HTTP 401: laporkan kemungkinan sekatan embedding/akses dan hentikan sebelum yt-dlp.
   - HTTP 403 atau kegagalan rangkaian: status tidak dapat disahkan; hentikan proses.
   - HTTP 404: laporkan video tidak tersedia.
3. Jalankan yt-dlp dengan konfigurasi standard untuk membaca metadata dan format sahaja. Tiada cookies, login, proxy atau pertukaran player-client.
4. Pilih hanya satu URL MP4 progresif melalui HTTP(S) yang mengandungi audio dan video dalam format sama. HLS/DASH serta audio/video yang terpisah tidak dipilih.
5. Paparkan calon URL sementara di terminal. Salin secara manual ke channel Discord ujian.

## Tafsiran status

- \`EMBEDDING_RESTRICTED\`: oEmbed HTTP 401 atau extractor menyatakan larangan embedding secara jelas.
- \`ACCESS_RESTRICTED\`: oEmbed HTTP 403; sebab tepat tidak disimpulkan.
- \`PRECHECK_UNAVAILABLE\` / \`PRECHECK_FAILED\`: semakan tidak dapat disahkan, jadi extraction tidak diteruskan.
- \`CANDIDATE_READY\`: calon MP4 ditemukan; **belum membuktikan** Discord berjaya memaparkan pemain.
- \`NO_DISCORD_FRIENDLY_MP4\`: tiada MP4 progresif gabungan audio/video; lazim untuk live HLS/DASH.
- \`EXTRACTION_FAILED\`: yt-dlp gagal membaca maklumat/format selepas semakan awal.

HTTP 200 daripada oEmbed hanya saringan awal, bukan jaminan mutlak playback. Polisi kandungan, tuntutan pihak ketiga, keperluan header, URL CDN bertempoh dan sokongan format Discord masih boleh menyebabkan playback gagal. URL calon mungkin tamat tempoh.

## Pengasingan

- Tidak mengubah \`src/video.js\`, \`src/index.js\`, command video, \`package.json\` atau sistem muzik.
- Modul tidak diimport oleh bot utama dan tidak menghantar mesej Discord.
- Tiada muat turun fail video, cookies, login, proxy atau client alternatif.
- Video yang embedding-nya disekat tidak diteruskan untuk mendapatkan URL media.
- Jangan tandakan eksperimen berjaya sehingga URL calon diuji secara manual pada Discord desktop dan Android.
