$ErrorActionPreference = "Stop"

$AndroidRoot = Split-Path -Parent $PSScriptRoot
$SigningDirectory = Join-Path $AndroidRoot "signing"
$KeystorePath = Join-Path $SigningDirectory "kirin-bots-upload.jks"

if (Test-Path $KeystorePath) {
    throw "Keystore already exists at $KeystorePath. Do not overwrite it; keep using the original signing key."
}

$keytool = Get-Command keytool -ErrorAction SilentlyContinue
if (-not $keytool) {
    throw "keytool was not found. Install a JDK and ensure keytool is on PATH."
}

New-Item -ItemType Directory -Force -Path $SigningDirectory | Out-Null

Write-Host ""
Write-Host "Kirin Bots Android signing key"
Write-Host "Alias: kirinbots"
Write-Host "Certificate: CN=Kirin Bots, OU=Android, O=Lanzkila"
Write-Host "Location: Kuala Lumpur, Wilayah Persekutuan Kuala Lumpur, Malaysia"
Write-Host "Validity: 10,000 days"
Write-Host ""
Write-Host "Enter a strong password when keytool asks for the keystore password."
Write-Host "When asked for the key password, press ENTER to reuse the same password."
Write-Host ""

& $keytool.Source -genkeypair -v -noprompt `
    -keystore $KeystorePath `
    -storetype JKS `
    -alias kirinbots `
    -keyalg RSA `
    -keysize 2048 `
    -sigalg SHA256withRSA `
    -validity 10000 `
    -dname "CN=Kirin Bots, OU=Android, O=Lanzkila, L=Kuala Lumpur, ST=Wilayah Persekutuan Kuala Lumpur, C=MY"

if ($LASTEXITCODE -ne 0) {
    if (Test-Path $KeystorePath) { Remove-Item -Force $KeystorePath }
    throw "Keystore generation failed."
}

Write-Host ""
Write-Host "Keystore created: $KeystorePath"
Write-Host "Keep this file safe. Never regenerate it for normal app updates."
Write-Host "Next: run android/tools/copy-signing-keystore-secret.ps1"
