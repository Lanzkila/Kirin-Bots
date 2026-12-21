# PowerShell Direct Source Overwrite

Gunakan template ini apabila pengguna meminta kemas kini fail source terus daripada GitHub Raw ke folder projek PC.

## Peraturan wajib

1. Kekalkan bentuk PowerShell asal pengguna: `$root`, `$paths`, carian `$target`, fail sementara `$temp`, `Invoke-WebRequest`, pemeriksaan sintaks, kemudian `Copy-Item` terus ke target.
2. **Jangan cipta fail backup `.bak`.** Pengguna membuat ZIP projek sendiri sebelum overwrite apabila mahu salinan keselamatan.
3. Jangan gunakan ZIP download, `git pull`, clone semula, reset, clean, atau padam folder.
4. Jangan tambah sistem patch/rollback atau loop baharu jika pengguna hanya minta menyesuaikan template satu fail. Kekalkan template ringkas ini dan ubah hanya nama fail, path tempatan, serta URL Raw yang diperlukan.
5. Semak sintaks fail sementara sebelum overwrite. Jika semakan gagal, buang fail sementara dan hentikan proses tanpa menyentuh fail asal.
6. Untuk beberapa fail, kekalkan corak overwrite yang telah dipersetujui. Jangan ubah corak asas kepada updater lain tanpa diminta.
7. **Selepas semua fail berjaya di-overwrite, buka satu tetingkap PowerShell baharu di folder projek.** Letakkan arahan pembuka di penghujung skrip, selepas semua loop overwrite dan mesej kejayaan. Jangan letakkannya di dalam loop kerana ia akan membuka banyak tetingkap.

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

## Buka PowerShell selepas overwrite

Untuk skrip yang mengemas kini beberapa fail, letakkan arahan ini **sekali sahaja di hujung skrip**, selepas semua fail selesai disalin dan mesej kejayaan dipaparkan:

```powershell
Start-Process powershell.exe -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location -LiteralPath '$root'"
)
```

Hasilnya, satu tetingkap PowerShell baharu akan terbuka dan kekal pada folder projek, contohnya:

```powershell
PS C:\Users\USER\Desktop\PG Bot>
```

Arahan ini hanya membuka PowerShell di folder projek. Ia **tidak** menjalankan `npm start`, tidak melancarkan bot, dan tidak membuka tetingkap berulang kali.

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

## Versi Python — tanpa backup

Gunakan corak PowerShell yang sama untuk source Python. Pemeriksaan sintaks dibuat menggunakan Python AST supaya fail sementara tidak menghasilkan folder `__pycache__` dalam projek.

Contoh ini mengemas kini satu fail Python pada satu masa. Untuk modul dalam subfolder, masukkan laluan relatif penuh pada kedua-dua entri `$paths` dan URL Raw.

```powershell
$root = "C:\Users\USER\Desktop\PG Bot"

$paths = @(
    (Join-Path $root "windows-python\src\nama-fail.py"),
    (Join-Path $root "src\nama-fail.py")
)

$target = $paths | Where-Object {
    Test-Path -LiteralPath $_
} | Select-Object -First 1

if (-not $target) {
    throw "nama-fail.py tidak dijumpai. Folder PG Bot tidak diubah."
}

$temp = Join-Path $env:TEMP "kirin-nama-fail.py"

# Ambil fail terbaru dari GitHub main
Invoke-WebRequest `
    -Uri "https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/windows-python/src/nama-fail.py" `
    -OutFile $temp

# Semak sintaks Python sebelum overwrite
py -3.14 -c "import ast, pathlib, sys; ast.parse(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))" $temp

if ($LASTEXITCODE -ne 0) {
    Remove-Item $temp -Force
    throw "Semakan sintaks gagal. Fail asal tidak diubah."
}

# Overwrite fail sedia ada tanpa backup
Copy-Item $temp $target -Force
Remove-Item $temp -Force

Write-Host "Fail Python berjaya dikemas kini: $target"
```

Selepas proses overwrite Python selesai, gunakan arahan pembuka PowerShell yang sama di atas, sekali sahaja di hujung skrip.

## Path source Python Kirin-Bots

- Folder PC: `windows-python\src\nama-fail.py`
- GitHub Raw: `https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/windows-python/src/nama-fail.py`
- Gunakan `py -3.14` untuk semakan sintaks, selaras dengan versi Python yang disyorkan dalam README Python.
- Untuk fail dalam subfolder, contohnya `runtime\music.py`, gunakan `windows-python\src\runtime\music.py` pada PC dan `windows-python/src/runtime/music.py` pada URL Raw.

Fail Python yang ditimpa ialah fail versi baru. Tiada fail `.bak`, tiada ZIP, dan tiada folder projek lain disentuh.
