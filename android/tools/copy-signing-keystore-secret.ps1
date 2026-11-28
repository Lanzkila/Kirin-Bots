$ErrorActionPreference = "Stop"

$AndroidRoot = Split-Path -Parent $PSScriptRoot
$KeystorePath = Join-Path $AndroidRoot "signing/kirin-bots-upload.jks"

if (-not (Test-Path $KeystorePath)) {
    throw "Keystore not found. Run android/tools/generate-signing-keystore.ps1 first."
}

$bytes = [System.IO.File]::ReadAllBytes($KeystorePath)
$base64 = [Convert]::ToBase64String($bytes)
Set-Clipboard -Value $base64

Write-Host "Base64 keystore value copied to clipboard."
Write-Host "Paste it into GitHub repository Actions secret: ANDROID_SIGNING_KEYSTORE_BASE64"
Write-Host "Do not paste the keystore or its password into chat, issues, commits, or logs."
