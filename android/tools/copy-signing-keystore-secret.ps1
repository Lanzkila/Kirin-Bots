$ErrorActionPreference = "Stop"

$AndroidRoot = Split-Path -Parent $PSScriptRoot
$KeystorePath = Join-Path $AndroidRoot "signing/kirin-bots-upload.jks"

if (-not (Test-Path -LiteralPath $KeystorePath -PathType Leaf)) {
    throw "Keystore not found. Run generate-signing-keystore.cmd first."
}

$bytes = [System.IO.File]::ReadAllBytes($KeystorePath)
$base64 = [Convert]::ToBase64String($bytes)

$setClipboard = Get-Command Set-Clipboard -ErrorAction SilentlyContinue
if ($setClipboard) {
    Set-Clipboard -Value $base64
} else {
    $clip = Get-Command clip.exe -ErrorAction SilentlyContinue
    if (-not $clip) {
        throw "Neither Set-Clipboard nor clip.exe is available. Run this on Windows with clipboard support."
    }
    $base64 | & $clip.Source
}

Write-Host "Base64 keystore value copied to clipboard."
Write-Host "Paste it into GitHub repository Actions secret: ANDROID_SIGNING_KEYSTORE_BASE64"
Write-Host "Do not paste the keystore or its password into chat, issues, commits, or logs."
