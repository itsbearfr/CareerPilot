# Standalone helper. Accept only bounded 8-bit pixels on stdin, never a path or document.
param([Parameter(Mandatory=$true)][ValidateRange(32,2400)][int]$Width,
      [Parameter(Mandatory=$true)][ValidateRange(32,2400)][int]$Height)
$ErrorActionPreference = "Stop"
try {
    if ($Width * $Height -gt 4000000) { exit 2 }
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
    $null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapPixelFormat,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
    $null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
    $null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
    $language = [Windows.Globalization.Language]::new("en-US")
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
    if ($null -eq $engine) { exit 3 }
    $reader = [IO.BinaryReader]::new([Console]::OpenStandardInput())
    $pixels = $reader.ReadBytes($Width * $Height + 1)
    if ($pixels.Length -ne $Width * $Height) { exit 2 }
    $buffer = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($pixels)
    $bitmap = [Windows.Graphics.Imaging.SoftwareBitmap]::CreateCopyFromBuffer(
        $buffer, [Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8, $Width, $Height)
    $bridge = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq "AsTask" -and $_.IsGenericMethod -and
        $_.GetGenericArguments().Length -eq 1 -and $_.GetParameters().Length -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    } | Select-Object -First 1
    $operation = $engine.RecognizeAsync($bitmap)
    $task = $bridge.MakeGenericMethod([Windows.Media.Ocr.OcrResult]).Invoke($null, @($operation))
    if (-not $task.Wait(8000)) { exit 4 }
    $text = ($task.Result.Lines | ForEach-Object { $_.Text }) -join [Environment]::NewLine
    if ($text.Length -gt 16000) { exit 2 }
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    [Console]::Write($text)
} catch {
    exit 5
}
