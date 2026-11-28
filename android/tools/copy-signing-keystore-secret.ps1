$ErrorActionPreference = "Stop"

$AndroidRoot = Split-Path -Parent $PSScriptRoot
$SigningDirectory = Join-Path $AndroidRoot "signing"
$KeystorePath = Join-Path $SigningDirectory "kirin-bots-upload.jks"
$Base64Path = Join-Path $SigningDirectory "kirin-bots-upload.base64.txt"

if (-not (Test-Path -LiteralPath $KeystorePath -PathType Leaf)) {
    throw "Keystore not found. Run generate-signing-keystore.cmd first."
}

New-Item -ItemType Directory -Force -Path $SigningDirectory | Out-Null

$bytes = [System.IO.File]::ReadAllBytes($KeystorePath)
$base64 = [Convert]::ToBase64String($bytes)

# Always save a local copy so the owner can paste it manually if clipboard access fails.
[System.IO.File]::WriteAllText($Base64Path, $base64, [System.Text.Encoding]::ASCII)

$clipboardCopied = $false

try {
    $setClipboard = Get-Command Set-Clipboard -ErrorAction SilentlyContinue
    if ($setClipboard) {
        Set-Clipboard -Value $base64 -ErrorAction Stop
        $clipboardCopied = $true
    }
} catch {
    $clipboardCopied = $false
}

if (-not $clipboardCopied) {
    $clipPath = Join-Path $env:SystemRoot "System32/clip.exe"
    if (Test-Path -LiteralPath $clipPath -PathType Leaf) {
        $processInfo = New-Object System.Diagnostics.ProcessStartInfo
        $processInfo.FileName = $clipPath
        $processInfo.UseShellExecute = $false
        $processInfo.RedirectStandardInput = $true
        $processInfo.CreateNoWindow = $true

        $process = New-Object System.Diagnostics.Process
        $process.StartInfo = $processInfo
        [void]$process.Start()
        $process.StandardInput.Write($base64)
        $process.StandardInput.Close()
        $process.WaitForExit()

        if ($process.ExitCode -eq 0) {
            $clipboardCopied = $true
        }
    }
}

Write-Host ""
Write-Host "Base64 text file created:"
Write-Host $Base64Path
if ($clipboardCopied) {
    Write-Host "Base64 value was also copied to the clipboard."
    Write-Host "You can paste it directly into ANDROID_SIGNING_KEYSTORE_BASE64."
} else {
    Write-Warning "Clipboard copy was unavailable. Open the Base64 text file above, press Ctrl+A, then Ctrl+C."
}
Write-Host ""
Write-Host "The signing folder is excluded from Git. Do not upload this file publicly."
Write-Host "Do not paste the keystore or its password into chat, issues, commits, or logs."
