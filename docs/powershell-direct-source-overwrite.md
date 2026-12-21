# PowerShell Direct Source Overwrite

Gunakan template ini apabila pengguna meminta kemas kini fail source terus daripada GitHub Raw ke folder projek PC.

## Peraturan wajib

1. Kekalkan bentuk PowerShell asal pengguna: `$root`, `$paths`, carian `$target`, fail sementara `$temp`, `Invoke-WebRequest`, `node --check`, kemudian `Copy-Item` terus ke target.
2. **Jangan cipta fail backup `.bak`.** Pengguna membuat ZIP projek sendiri sebelum overwrite apabila mahu salinan keselamatan.
3. Jangan gunakan ZIP download, `git pull`, clone semula, reset, clean, atau padam folder.
4. Jangan tambah sistem patch/rollback atau loop baharu jika pengguna hanya minta menyesuaikan template satu fail. Kekalkan template ringkas ini dan ubah hanya nama fail, path tempatan, serta URL Raw yang diperlukan.
5. Semak sintaks fail sementara sebelum overwrite. Jika semakan gagal, buang fail sementara dan hentikan proses tanpa menyentuh fail asal.
6. Untuk beberapa fail, gunakan blok yang sama bagi setiap fail; jangan tukar corak asas kepada updater lain tanpa diminta.

## Template asal — tanpa backup

```powershell
$root = "C:\Users\USER\Desktop\PG Bot"

$paths = @(
    (Join-Path $root "windows\src\nama-fail.js"),
    (Join-Path $root "src\nama-fail.js")
)

$target = $paths | Where-Object {
    Test-Path -LiteralPath $_
} | Select-Object -First 1

if (-not $target) {
    throw "nama-fail.js tidak dijumpai. Folder PG Bot tidak diubah."
}

$temp = Join-Path $env:TEMP "kirin-nama-fail.js"

# Ambil fail terbaru dari GitHub main
Invoke-WebRequest `
    -Uri "https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/windows/src/nama-fail.js" `
    -OutFile $temp

# Semak sintaks sebelum overwrite
node --check $temp

if ($LASTEXITCODE -ne 0) {
    Remove-Item $temp -Force
    throw "Semakan sintaks gagal. Fail asal tidak diubah."
}

# Overwrite fail sedia ada tanpa backup
Copy-Item $temp $target -Force
Remove-Item $temp -Force

Write-Host "Fail berjaya dikemas kini: $target"
```

## Path source Node.js Kirin-Bots

Untuk source Node.js dalam repo ini, folder dan URL sebenar ialah:

- Folder PC: `window-nodejs\src\nama-fail.js`
- GitHub Raw: `https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/window-nodejs/src/nama-fail.js`

Oleh itu, apabila template digunakan untuk Kirin-Bots sendiri, sesuaikan dua path itu kepada `window-nodejs\src` dan `window-nodejs/src`. Path `windows\src` dalam template umum hanya digunakan untuk projek yang memang mempunyai susunan folder tersebut.

## Kesan overwrite

- Fail `.js` ialah versi baru dan akan digunakan oleh aplikasi.
- Tiada fail `.bak` dihasilkan.
- Fail lain dan folder lain tidak disentuh.
- Jika sintaks tidak lulus, fail asal kekal seperti sedia ada.
