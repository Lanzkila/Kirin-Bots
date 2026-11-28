$ErrorActionPreference = "Stop"

$AndroidRoot = Split-Path -Parent $PSScriptRoot
$SigningDirectory = Join-Path $AndroidRoot "signing"
$KeystorePath = Join-Path $SigningDirectory "kirin-bots-upload.jks"

if (Test-Path -LiteralPath $KeystorePath) {
    throw "Keystore already exists at $KeystorePath. Do not overwrite it; keep using the original signing key."
}

function Find-Keytool {
    $candidates = @()

    if ($env:JAVA_HOME) {
        $candidates += (Join-Path $env:JAVA_HOME "bin/keytool.exe")
        $candidates += (Join-Path $env:JAVA_HOME "bin/keytool")
    }

    if ($env:ANDROID_STUDIO_JBR) {
        $candidates += (Join-Path $env:ANDROID_STUDIO_JBR "bin/keytool.exe")
    }

    $programFiles = [Environment]::GetEnvironmentVariable("ProgramFiles")
    $programFilesX86 = [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
    $localAppData = [Environment]::GetFolderPath("LocalApplicationData")

    foreach ($root in @($programFiles, $programFilesX86, $localAppData)) {
        if ([string]::IsNullOrWhiteSpace($root)) { continue }
        $candidates += (Join-Path $root "Android/Android Studio/jbr/bin/keytool.exe")
        $candidates += (Join-Path $root "Android Studio/jbr/bin/keytool.exe")
    }

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }

    $command = Get-Command -Name @("keytool.exe", "keytool") -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1

    if ($command) {
        if ($command.Path) { return $command.Path }
        if ($command.Source) { return $command.Source }
        if ($command.Definition) { return $command.Definition }
    }

    return $null
}

$keytoolPath = Find-Keytool
if (-not $keytoolPath) {
    throw @"
Java keytool was not found.
Install a JDK or Android Studio, or set JAVA_HOME to the JDK folder.
The script also checks the standard Android Studio JBR locations automatically.
"@
}

New-Item -ItemType Directory -Force -Path $SigningDirectory | Out-Null

Write-Host ""
Write-Host "Kirin Bots Android signing key"
Write-Host "Alias: kirinbots"
Write-Host "Certificate: CN=Kirin Bots, OU=Android, O=Lanzkila"
Write-Host "Location: Kuala Lumpur, Wilayah Persekutuan Kuala Lumpur, Malaysia"
Write-Host "Validity: 10,000 days"
Write-Host "Using keytool: $keytoolPath"
Write-Host ""
Write-Host "Enter a strong password when keytool asks for the keystore password."
Write-Host "When asked for the key password, press ENTER to use the same password."
Write-Host ""

# Let keytool prompt securely in the console. Do not put passwords in command-line arguments.
$keytoolArguments = @(
    "-genkeypair", "-v",
    "-keystore", $KeystorePath,
    "-storetype", "JKS",
    "-alias", "kirinbots",
    "-keyalg", "RSA",
    "-keysize", "2048",
    "-sigalg", "SHA256withRSA",
    "-validity", "10000",
    "-dname", "CN=Kirin Bots, OU=Android, O=Lanzkila, L=Kuala Lumpur, ST=Wilayah Persekutuan Kuala Lumpur, C=MY"
)
& $keytoolPath @keytoolArguments

$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) {
    if (Test-Path -LiteralPath $KeystorePath) {
        Remove-Item -LiteralPath $KeystorePath -Force
    }
    throw "Keystore generation failed (keytool exit code: $exitCode)."
}

if (-not (Test-Path -LiteralPath $KeystorePath -PathType Leaf)) {
    throw "keytool reported success but the keystore file was not created."
}

Write-Host ""
Write-Host "Keystore created: $KeystorePath"
Write-Host "The android/signing folder is excluded from Git."
Write-Host "Keep this file safe. Never regenerate it for normal app updates."
Write-Host "Next: run android/tools/copy-signing-keystore-secret.cmd"
