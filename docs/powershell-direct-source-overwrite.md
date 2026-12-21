# PowerShell Direct Source Overwrite

Gunakan template ini apabila pengguna meminta kemas kini fail source terus daripada GitHub Raw ke folder projek PC.

## Peraturan wajib

1. Kekalkan corak PowerShell pengguna: `$root`, senarai `$files`, carian `$target`, fail sementara `$temp`, `Invoke-WebRequest`, semakan sintaks, kemudian `Copy-Item` terus ke target.
2. **Jangan cipta fail backup `.bak`.** Pengguna membuat ZIP projek sendiri sebelum overwrite apabila mahu salinan keselamatan.
3. Jangan gunakan ZIP download, `git pull`, clone semula, reset, clean, atau padam folder.
4. Untuk beberapa fail, kekalkan satu skrip lengkap: semak dan muat turun semua fail, overwrite fail, paparkan mesej selesai, kemudian buka PowerShell baharu di folder projek.
5. Arahan `Start-Process` mesti berada sekali sahaja di penghujung skrip, di luar semua loop. Jangan asingkan ia sebagai skrip kedua atau letakkannya di dalam loop.
6. Semak sintaks setiap fail sementara sebelum overwrite. Jika semakan gagal, fail asal tidak disentuh.

## Template Node.js — empat fail dalam satu skrip

Contoh ini dikemas kini berdasarkan empat fail Music Kirin-Bots. Untuk set fail lain, ubah senarai `$files` sahaja. URL Raw menggunakan source Node.js sebenar dalam repo.

```powershell
$root = "C:\Users\USER\Desktop\PG Bot"

$files = @(
    "music-panel.js",
    "music.js",
    "music-store.js",
    "index.js"
)

$updates = @()

foreach ($name in $files) {

    $paths = @(
        (Join-Path $root "window-nodejs\src\$name"),
        (Join-Path $root "windows\src\$name"),
        (Join-Path $root "src\$name")
    )

    $target = $paths | Where-Object {
        Test-Path -LiteralPath $_
    } | Select-Object -First 1

    if (-not $target) {
        foreach ($update in $updates) {
            Remove-Item $update.Temp -Force -ErrorAction SilentlyContinue
        }
        throw "$name tidak dijumpai. Folder PG Bot tidak diubah."
    }

    $temp = Join-Path $env:TEMP "kirin-$name"

    # Ambil fail terbaru dari GitHub main
    Invoke-WebRequest `
        -Uri "https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/window-nodejs/src/$name" `
        -OutFile $temp

    # Semak sintaks sebelum overwrite
    node --check $temp

    if ($LASTEXITCODE -ne 0) {
        Remove-Item $temp -Force -ErrorAction SilentlyContinue
        foreach ($update in $updates) {
            Remove-Item $update.Temp -Force -ErrorAction SilentlyContinue
        }
        throw "Semakan sintaks $name gagal. Fail asal tidak diubah."
    }

    $updates += [PSCustomObject]@{
        Name   = $name
        Target = $target
        Temp   = $temp
    }

    Write-Host "LULUS: $name" -ForegroundColor Green
}

# Overwrite semua fail tanpa menghasilkan backup .bak
foreach ($update in $updates) {

    Copy-Item $update.Temp $update.Target -Force
    Remove-Item $update.Temp -Force

    Write-Host "Fail berjaya dikemas kini: $($update.Target)" -ForegroundColor Green
}

Write-Host "`nSEMUA 4 FAIL MUSIC BERJAYA DIKEMAS KINI!" -ForegroundColor Green

# Buka PowerShell baharu di folder projek selepas semua overwrite selesai
Start-Process powershell.exe -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location -LiteralPath '$root'"
)
```

Selepas skrip selesai, satu tetingkap PowerShell baharu terbuka dan kekal pada:

```powershell
PS C:\Users\USER\Desktop\PG Bot>
```

Arahan ini hanya membuka PowerShell di folder projek. Ia tidak menjalankan `npm start` atau melancarkan bot. Tetingkap dibuka sekali sahaja selepas semua fail selesai dikemas kini.

## Template satu fail — tanpa backup

Jika hanya satu fail perlu dikemas kini, gunakan corak ringkas ini. Untuk Kirin-Bots, gunakan path source `window-nodejs\src` pada PC dan `window-nodejs/src` pada URL Raw.

```powershell
$root = "C:\Users\USER\Desktop\PG Bot"

$paths = @(
    (Join-Path $root "window-nodejs\src\nama-fail.js"),
    (Join-Path $root "src\nama-fail.js")
)

$target = $paths | Where-Object {
    Test-Path -LiteralPath $_
} | Select-Object -First 1

if (-not $target) {
    throw "nama-fail.js tidak dijumpai. Folder PG Bot tidak diubah."
}

$temp = Join-Path $env:TEMP "kirin-nama-fail.js"

Invoke-WebRequest `
    -Uri "https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/window-nodejs/src/nama-fail.js" `
    -OutFile $temp

node --check $temp

if ($LASTEXITCODE -ne 0) {
    Remove-Item $temp -Force
    throw "Semakan sintaks gagal. Fail asal tidak diubah."
}

Copy-Item $temp $target -Force
Remove-Item $temp -Force

Write-Host "Fail berjaya dikemas kini: $target"
```

## Template Python — berbilang fail dalam satu skrip

Masukkan nama semua fail Python yang hendak dikemas kini dalam senarai `$files`. Gantikan nama contoh dengan nama fail sebenar. Semua fail dimuat turun dan diperiksa menggunakan Python AST dahulu; proses overwrite hanya bermula selepas semua fail lulus pemeriksaan.

```powershell
$root = "C:\Users\USER\Desktop\PG Bot"

$files = @(
    "nama-fail-1.py",
    "nama-fail-2.py",
    "nama-fail-3.py",
    "nama-fail-4.py"
)

$updates = @()

foreach ($name in $files) {

    $paths = @(
        (Join-Path $root "windows-python\src\$name"),
        (Join-Path $root "src\$name")
    )

    $target = $paths | Where-Object {
        Test-Path -LiteralPath $_
    } | Select-Object -First 1

    if (-not $target) {
        foreach ($update in $updates) {
            Remove-Item $update.Temp -Force -ErrorAction SilentlyContinue
        }
        throw "$name tidak dijumpai. Folder PG Bot tidak diubah."
    }

    $temp = Join-Path $env:TEMP "kirin-$name"

    # Ambil fail terbaru dari GitHub main
    Invoke-WebRequest `
        -Uri "https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/windows-python/src/$name" `
        -OutFile $temp

    # Semak sintaks Python sebelum overwrite
    py -3.14 -c "import ast, pathlib, sys; ast.parse(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))" $temp

    if ($LASTEXITCODE -ne 0) {
        Remove-Item $temp -Force -ErrorAction SilentlyContinue
        foreach ($update in $updates) {
            Remove-Item $update.Temp -Force -ErrorAction SilentlyContinue
        }
        throw "Semakan sintaks $name gagal. Fail asal tidak diubah."
    }

    $updates += [PSCustomObject]@{
        Name   = $name
        Target = $target
        Temp   = $temp
    }

    Write-Host "LULUS: $name" -ForegroundColor Green
}

# Overwrite semua fail tanpa menghasilkan backup .bak
foreach ($update in $updates) {

    Copy-Item $update.Temp $update.Target -Force
    Remove-Item $update.Temp -Force

    Write-Host "Fail Python berjaya dikemas kini: $($update.Target)" -ForegroundColor Green
}

Write-Host "`nSEMUA $($files.Count) FAIL PYTHON BERJAYA DIKEMAS KINI!" -ForegroundColor Green

# Buka PowerShell baharu di folder projek selepas semua overwrite selesai
Start-Process powershell.exe -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location -LiteralPath '$root'"
)
```

Selepas skrip Python selesai, satu tetingkap PowerShell baharu terbuka dan kekal pada:

```powershell
PS C:\Users\USER\Desktop\PG Bot>
```

Arahan ini hanya membuka PowerShell di folder projek. Ia tidak menjalankan bot atau aplikasi lain. Tetingkap dibuka sekali sahaja selepas semua fail selesai dikemas kini.

## Path source Kirin-Bots

- Node.js PC: `window-nodejs\src\nama-fail.js`
- Node.js Raw: `https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/window-nodejs/src/nama-fail.js`
- Python PC: `windows-python\src\nama-fail.py`
- Python Raw: `https://raw.githubusercontent.com/Lanzkila/Kirin-Bots/main/windows-python/src/nama-fail.py`
- Untuk fail dalam subfolder, masukkan laluan relatif penuh pada path PC dan URL Raw.

## Kesan overwrite

- Fail source diganti dengan versi terkini daripada GitHub main.
- Tiada fail `.bak` dihasilkan.
- Fail lain dan folder lain tidak disentuh.
- Jika semakan sintaks gagal, proses overwrite tidak bermula dan fail asal kekal seperti sedia ada.
