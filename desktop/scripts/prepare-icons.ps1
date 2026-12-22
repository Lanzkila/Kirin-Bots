$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$sourcePath = Join-Path $PSScriptRoot '..\ui\assets\kirinbots-brand.png'
$outputPath = Join-Path $PSScriptRoot '..\ui\assets\kirinbots-app-icon.png'
New-Item -ItemType Directory -Path (Split-Path -Parent $outputPath) -Force | Out-Null
$source = $null; $canvas = $null; $graphics = $null
try {
    $source = [System.Drawing.Bitmap]::new($sourcePath)
    if ($source.Width -ne 256 -or $source.Height -ne 256) { throw "Expected canonical 256x256 brand PNG." }
    # Exclude the wordmark so Windows shell icon sizes show the mascot clearly.
    $visibleHeight = [int][Math]::Floor($source.Height * 0.75)
    $left = $source.Width; $top = $visibleHeight; $right = -1; $bottom = -1
    for ($y = 0; $y -lt $visibleHeight; $y++) {
        for ($x = 0; $x -lt $source.Width; $x++) {
            if ($source.GetPixel($x, $y).A -gt 12) {
                if ($x -lt $left) { $left = $x }; if ($x -gt $right) { $right = $x }
                if ($y -lt $top) { $top = $y }; if ($y -gt $bottom) { $bottom = $y }
            }
        }
    }
    if ($right -lt $left -or $bottom -lt $top) { throw "No mascot pixels found in the icon crop area." }
    $padding = 5
    $left = [Math]::Max(0, $left - $padding); $top = [Math]::Max(0, $top - $padding)
    $right = [Math]::Min($source.Width - 1, $right + $padding); $bottom = [Math]::Min($visibleHeight - 1, $bottom + $padding)
    $cropWidth = $right - $left + 1; $cropHeight = $bottom - $top + 1
    $sourceRectangle = [System.Drawing.Rectangle]::new($left, $top, $cropWidth, $cropHeight)
    $canvas = [System.Drawing.Bitmap]::new(512, 512, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $graphics = [System.Drawing.Graphics]::FromImage($canvas)
    $graphics.Clear([System.Drawing.Color]::Transparent)
    $graphics.CompositingMode = [System.Drawing.Drawing2D.CompositingMode]::SourceOver
    $graphics.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
    $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
    $scale = [Math]::Min(468.0 / $cropWidth, 468.0 / $cropHeight)
    $targetWidth = [int][Math]::Round($cropWidth * $scale); $targetHeight = [int][Math]::Round($cropHeight * $scale)
    $targetX = [int][Math]::Floor((512 - $targetWidth) / 2); $targetY = [int][Math]::Floor((512 - $targetHeight) / 2)
    $target = [System.Drawing.Rectangle]::new($targetX, $targetY, $targetWidth, $targetHeight)
    $graphics.DrawImage($source, $target, $sourceRectangle, [System.Drawing.GraphicsUnit]::Pixel)
    $canvas.Save($outputPath, [System.Drawing.Imaging.ImageFormat]::Png)
    Write-Output "Generated 512x512 mascot-first icon: $outputPath"
} finally {
    if ($graphics) { $graphics.Dispose() }; if ($canvas) { $canvas.Dispose() }; if ($source) { $source.Dispose() }
}
